import asyncio

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import ActivityEvent
from app.services.notify import collect, latest_ids


def test_each_event_is_reported_once():
    async def go():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine)() as session:
            seen = await latest_ids(session)
            session.add(ActivityEvent(kind="/start", telegram_id=1, name="ali"))
            await session.commit()
            first = await collect(session, seen, "all")
            second = await collect(session, seen, "all")
        await engine.dispose()
        return first, second

    first, second = asyncio.run(go())
    assert first == ["🚀 استارت ربات: @ali"]
    assert second == []
