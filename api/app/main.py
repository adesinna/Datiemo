"""The app. Run it with: uvicorn app.main:app"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings, get_settings
from app.db import create_engine
from app.errors import COMMON_RESPONSES, add_error_handlers
from app.logs import RequestLogMiddleware, configure_logging
from app.routes import health


def create_app(settings: Settings) -> FastAPI:
    configure_logging()
    engine = create_engine(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    app = FastAPI(
        title="Datiemo",
        lifespan=lifespan,
        responses=COMMON_RESPONSES,
        docs_url=None,
        redoc_url=None,
        redirect_slashes=False,  # a redirect would show the API's own address
    )
    app.state.engine = engine
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)

    app.add_middleware(RequestLogMiddleware)
    add_error_handlers(app)

    api = APIRouter(prefix="/api")
    api.include_router(health.router)
    app.include_router(api)
    return app


app = create_app(get_settings())
