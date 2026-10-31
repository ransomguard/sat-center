from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.core.config import settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    future=True
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    import app.models.user  # noqa
    import app.models.device  # noqa
    import app.models.equipment  # noqa
    import app.models.event_log  # noqa
    import app.models.campaign  # noqa
    import app.models.email_dispatch  # noqa
    import app.models.qr_code  # noqa
    import app.models.wifi_pro  # noqa
    import app.models.form_submit_log  # noqa

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
