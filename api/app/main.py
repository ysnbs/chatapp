import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from app import models  # noqa: F401  (enregistre les tables)
from app.config import DEFAULT_SECRET_KEY, settings
from app.database import Base, engine
from app.redis_client import redis
from app.routers import auth, conversations, users, ws

log = logging.getLogger("uvicorn.error")

STARTUP_ATTEMPTS = 30
STARTUP_DELAY_SECONDS = 2


async def init_db() -> None:
    """create_all avec réessais : Postgres peut ne pas être prêt au démarrage de l'API
    (premier lancement du conteneur, machine distante qui redémarre...)."""
    for attempt in range(1, STARTUP_ATTEMPTS + 1):
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            break
        except (SQLAlchemyError, OSError) as exc:
            if attempt == STARTUP_ATTEMPTS:
                raise
            log.warning("database not ready (%s/%s): %s", attempt, STARTUP_ATTEMPTS, exc)
            await asyncio.sleep(STARTUP_DELAY_SECONDS)

    # create_all ne crée pas un index sur une table qui existe déjà : on le fait ici.
    try:
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: models.conversation_pair_index.create(sync_conn, checkfirst=True)
            )
    except SQLAlchemyError as exc:
        log.error(
            "could not create unique index uq_conversation_pair (duplicate conversations "
            "already exist? see BUG_REPORT.pdf): %s",
            exc,
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.secret_key == DEFAULT_SECRET_KEY:
        log.warning("SECRET_KEY is the public default value: set SECRET_KEY in api/.env")
    await init_db()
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
