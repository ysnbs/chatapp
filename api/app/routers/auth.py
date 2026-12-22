from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import User
from app.schemas import LoginIn, Token, UserCreate, UserOut
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=201)
async def register(body: UserCreate, db: AsyncSession = Depends(get_db)):
    if await db.scalar(select(User).where(User.username == body.username)):
        raise HTTPException(409, "username already taken")
    user = User(username=body.username, password=hash_password(body.password))
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        # inscription concurrente du même username : la contrainte UNIQUE a tranché
        await db.rollback()
        raise HTTPException(409, "username already taken")
    await db.refresh(user)
    return user


@router.post("/login", response_model=Token)
async def login(body: LoginIn, db: AsyncSession = Depends(get_db)):
    user = await db.scalar(select(User).where(User.username == body.username))
    if not user or not verify_password(body.password, user.password):
        raise HTTPException(401, "invalid credentials")
    return Token(access_token=create_access_token(user.id), user_id=user.id)
