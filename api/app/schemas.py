from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from api.app.models import MessageStatus


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=4, max_length=72)  # limite bcrypt


class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: int


class ConversationCreate(BaseModel):
    user_id: int


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id_conv: int
    id_sender: int
    id_receiver: int


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    content: str
    time: datetime
    status: MessageStatus
    id_conv: int
    sender_id: int


class ConversationSummaryOut(BaseModel):
    id_conv: int
    user: UserOut
    last_message: MessageOut | None = None
    unread_count: int
