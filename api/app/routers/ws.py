"""
WebSocket : ws://host:8000/ws?token=<JWT>

Principe (livraison même si le destinataire est hors ligne) :
  1. Chaque message est TOUJOURS enregistré dans Postgres (status = send).
  2. On le publie ensuite sur le canal Redis du destinataire  "user:<id>".
     Redis PUBLISH renvoie le nombre d'abonnés : > 0  => destinataire connecté
     (sur n'importe quelle instance de l'API) => status = delivered.
     0 => destinataire hors ligne => le message reste "send" en base.
  3. À la connexion, le serveur envoie tous les messages "send" en attente
     du user, les passe à "delivered" et prévient les expéditeurs.
  4. Le client envoie {"type": "seen"} quand il lit une conversation => "seen".

Messages client -> serveur :
  {"type": "message", "conv_id": 1, "content": "salut"}
  {"type": "seen", "conv_id": 1}

Messages serveur -> client :
  {"type": "message", "id", "conv_id", "sender_id", "content", "time", "status"}
  {"type": "ack", "message": {...}}                      (confirmation à l'expéditeur)
  {"type": "status", "conv_id", "message_ids": [...], "status": "delivered"|"seen"}
  {"type": "error", "detail": "..."}

Le client doit dédupliquer par message id (un message peut arriver 2 fois
dans la fenêtre très courte de la connexion).
"""
import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.asyncio.client import PubSub
from sqlalchemy import or_, select, update

from app.database import SessionLocal
from app.models import Conversation, Message, MessageStatus
from app.redis_client import redis
from app.security import decode_token

router = APIRouter()

MAX_CONTENT_LENGTH = 5000


def is_id(value) -> bool:
    # bool est une sous-classe de int en Python : True ne doit pas valoir conv_id=1
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def channel(user_id: int) -> str:
    return f"user:{user_id}"


async def publish(user_id: int, payload: dict) -> int:
    """Publie sur le canal du user. Retourne le nb de connexions qui l'écoutent."""
    return await redis.publish(channel(user_id), json.dumps(payload))


def serialize(m: Message) -> dict:
    return {
        "type": "message",
        "id": m.id,
        "conv_id": m.id_conv,
        "sender_id": m.sender_id,
        "content": m.content,
        "time": m.time.isoformat(),
        "status": m.status.value,
    }


async def redis_to_ws(ws: WebSocket, pubsub: PubSub) -> None:
    """Relaye tout ce qui arrive sur le canal Redis du user vers sa websocket."""
    async for item in pubsub.listen():
        if item["type"] == "message":
            await ws.send_text(item["data"])


async def deliver_pending(user_id: int, ws: WebSocket) -> None:
    """Envoie les messages reçus pendant que le user était hors ligne."""
    async with SessionLocal() as db:
        pending = (
            await db.scalars(
                select(Message)
                .join(Conversation, Conversation.id_conv == Message.id_conv)
                .where(
                    or_(Conversation.id_sender == user_id, Conversation.id_receiver == user_id),
                    Message.sender_id != user_id,
                    Message.status == MessageStatus.send,
                )
                .order_by(Message.time, Message.id)
            )
        ).all()
        if not pending:
            return

        for m in pending:
            await ws.send_text(json.dumps(serialize(m)))

        # condition status == send : ne jamais faire reculer un message déjà "seen"
        await db.execute(
            update(Message)
            .where(Message.id.in_([m.id for m in pending]), Message.status == MessageStatus.send)
            .values(status=MessageStatus.delivered)
        )
        await db.commit()

    # prévenir chaque expéditeur (par conversation) que ses messages sont délivrés
    grouped: dict[tuple[int, int], list[int]] = {}
    for m in pending:
        grouped.setdefault((m.sender_id, m.id_conv), []).append(m.id)
    for (sender_id, conv_id), ids in grouped.items():
        await publish(
            sender_id,
            {"type": "status", "conv_id": conv_id, "message_ids": ids, "status": "delivered"},
        )


async def handle_message(user_id: int, data: dict, ws: WebSocket) -> None:
    conv_id = data.get("conv_id")
    content = data.get("content")
    content = content.strip() if isinstance(content, str) else ""
    if not is_id(conv_id) or not content:
        await ws.send_json({"type": "error", "detail": "conv_id and content are required"})
        return
    if len(content) > MAX_CONTENT_LENGTH:
        await ws.send_json(
            {"type": "error", "detail": f"content longer than {MAX_CONTENT_LENGTH} characters"}
        )
        return

    async with SessionLocal() as db:
        conv = await db.get(Conversation, conv_id)
        if not conv or user_id not in (conv.id_sender, conv.id_receiver):
            await ws.send_json({"type": "error", "detail": "conversation not found"})
            return
        receiver_id = conv.id_receiver if conv.id_sender == user_id else conv.id_sender

        # 1) persistance d'abord : le message ne peut plus être perdu
        msg = Message(content=content, id_conv=conv_id, sender_id=user_id)
        db.add(msg)
        await db.commit()
        await db.refresh(msg)

        # 2) push temps réel via Redis ; 0 abonné => destinataire hors ligne
        listeners = await publish(receiver_id, serialize(msg))
        if listeners > 0:
            # UPDATE conditionnel : si le destinataire a déjà envoyé "seen" entre le
            # publish et ici, on ne doit pas écraser "seen" par "delivered".
            await db.execute(
                update(Message)
                .where(Message.id == msg.id, Message.status == MessageStatus.send)
                .values(status=MessageStatus.delivered)
            )
            await db.commit()
            await db.refresh(msg)

    await ws.send_json({"type": "ack", "message": serialize(msg)})


async def handle_seen(user_id: int, data: dict) -> None:
    conv_id = data.get("conv_id")
    if not is_id(conv_id):
        return
    async with SessionLocal() as db:
        conv = await db.get(Conversation, conv_id)
        if not conv or user_id not in (conv.id_sender, conv.id_receiver):
            return
        other_id = conv.id_receiver if conv.id_sender == user_id else conv.id_sender

        ids = (
            await db.scalars(
                select(Message.id).where(
                    Message.id_conv == conv_id,
                    Message.sender_id == other_id,
                    Message.status != MessageStatus.seen,
                )
            )
        ).all()
        if not ids:
            return
        await db.execute(
            update(Message).where(Message.id.in_(ids)).values(status=MessageStatus.seen)
        )
        await db.commit()

    await publish(
        other_id, {"type": "status", "conv_id": conv_id, "message_ids": list(ids), "status": "seen"}
    )


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket, token: str):
    user_id = decode_token(token)
    if user_id is None:
        await ws.close(code=1008)  # policy violation : token invalide
        return
    await ws.accept()

    # On s'abonne AVANT de vider les messages en attente : rien ne peut passer entre les deux.
    pubsub = redis.pubsub()
    await pubsub.subscribe(channel(user_id))
    forward = asyncio.create_task(redis_to_ws(ws, pubsub))

    try:
        await deliver_pending(user_id, ws)
        while True:
            raw = await ws.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await ws.send_json({"type": "error", "detail": "invalid json"})
                continue
            if not isinstance(data, dict):
                continue
            if data.get("type") == "message":
                await handle_message(user_id, data, ws)
            elif data.get("type") == "seen":
                await handle_seen(user_id, data)
    except WebSocketDisconnect:
        pass
    finally:
        forward.cancel()
        await pubsub.unsubscribe(channel(user_id))
        await pubsub.aclose()
