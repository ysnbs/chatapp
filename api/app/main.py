from contextlib import asynccontextmanager
from pathlib import Path

from api.app.routers import auth, conversations, users
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from api.app.database import Base, engine
from api.app.redis_client import redis
from api.app.routers import ws
from api.app import models  # noqa: F401  (enregistre les tables)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await redis.aclose()
    await engine.dispose()


app = FastAPI(title="Chat API", lifespan=lifespan)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(conversations.router)
app.include_router(ws.router)

@app.get("/", include_in_schema=False)
async def home():
    return RedirectResponse(url="/client/")

# petit client de test : http://localhost:8000/client/
app.mount(
    "/client",
    StaticFiles(directory=Path(__file__).parent / "static", html=True),
    name="client",
)
