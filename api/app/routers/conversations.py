from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Conversation, Message, MessageStatus, User
from app.schemas import ConversationCreate, ConversationOut, ConversationSummaryOut, MessageOut
from app.security import get_current_user

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.post("", response_model=ConversationOut)
async def get_or_create_conversation(
    body: ConversationCreate,
    db: AsyncSession = Depends(get_db),
    me: User = Depends(get_current_user),
):
    """Retourne la conversation existante avec cet utilisateur, sinon la crée."""
    if body.user_id == me.id:
        raise HTTPException(400, "cannot chat with yourself")
    if not await db.get(User, body.user_id):
        raise HTTPException(404, "user not found")

    pair = select(Conversation).where(
        or_(
            and_(Conversation.id_sender == me.id, Conversation.id_receiver == body.user_id),
            and_(Conversation.id_sender == body.user_id, Conversation.id_receiver == me.id),
        )
    )
    conv = await db.scalar(pair)
    if not conv:
        conv = Conversation(id_sender=me.id, id_receiver=body.user_id)
        db.add(conv)
        try:
            await db.commit()
        except IntegrityError:
            # création concurrente : l'index unique uq_conversation_pair a gardé l'autre
            await db.rollback()
            conv = await db.scalar(pair)
        else:
            await db.refresh(conv)
    return conv


@router.get("", response_model=list[ConversationSummaryOut])
async def my_conversations(db: AsyncSession = Depends(get_db), me: User = Depends(get_current_user)):
    conversations = (
        await db.scalars(
            select(Conversation).where(
                or_(Conversation.id_sender == me.id, Conversation.id_receiver == me.id)
            )
        )
    ).all()

    summaries = []
    for conv in conversations:
        other_id = conv.id_receiver if conv.id_sender == me.id else conv.id_sender
        other_user = await db.get(User, other_id)
        last_message = await db.scalar(
            select(Message)
            .where(Message.id_conv == conv.id_conv)
            .order_by(Message.time.desc(), Message.id.desc())
            .limit(1)
        )
        unread_count = await db.scalar(
            select(func.count(Message.id)).where(
                Message.id_conv == conv.id_conv,
                Message.sender_id != me.id,
                Message.status != MessageStatus.seen,
            )
        )
        summaries.append(
            {
                "id_conv": conv.id_conv,
                "user": other_user,
                "last_message": last_message,
                "unread_count": unread_count or 0,
            }
        )

    summaries.sort(
        key=lambda summary: (
            summary["last_message"].time
            if summary["last_message"]
            else datetime.min.replace(tzinfo=timezone.utc),
            summary["id_conv"],
        ),
        reverse=True,
    )
    return summaries


@router.get("/{id_conv}/messages", response_model=list[MessageOut])
async def history(
    id_conv: int,
    db: AsyncSession = Depends(get_db),
    me: User = Depends(get_current_user),
):
    conv = await db.get(Conversation, id_conv)
    if not conv or me.id not in (conv.id_sender, conv.id_receiver):
        raise HTTPException(404, "conversation not found")
    result = await db.scalars(
        select(Message).where(Message.id_conv == id_conv).order_by(Message.time, Message.id)
    )
    return result.all()
