import pytest_asyncio
from app.core.database import engine, Base, AsyncSessionLocal
from app.core.seed import seed_initial_data


@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    """각 테스트마다 테스트 전용 DB 스키마를 재생성하고 초기 시드 데이터를 적재하여 격리 보장"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSessionLocal() as session:
        await seed_initial_data(session)
    yield
