import enum
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class MessageStatus(str, enum.Enum):
    send = "send"
    delivered = "delivered"
    seen = "seen"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    password: Mapped[str] = mapped_column(String(255))  # hash bcrypt, jamais en clair


class Conversation(Base):
    __tablename__ = "conversations"

    id_conv: Mapped[int] = mapped_column(primary_key=True)
    id_sender: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    id_receiver: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)


# Une seule conversation par paire d'utilisateurs, quel que soit le sens (A,B) ou (B,A).
conversation_pair_index = Index(
    "uq_conversation_pair",
    func.least(Conversation.id_sender, Conversation.id_receiver),
    func.greatest(Conversation.id_sender, Conversation.id_receiver),
    unique=True,
)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(ZoneInfo("Africa/Tunis"))
    )
    status: Mapped[MessageStatus] = mapped_column(
        Enum(MessageStatus, name="message_status"),
        default=MessageStatus.send,
        index=True,
    )
    id_conv: Mapped[int] = mapped_column(ForeignKey("conversations.id_conv"), index=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
