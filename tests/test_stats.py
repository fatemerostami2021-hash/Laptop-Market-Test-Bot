import asyncio
from datetime import date

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models import Listing
from app.services.stats import build_stats


def test_stats_counts_only_the_window():
    async def go():
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine)() as session:
            for day, status in ((date(2026, 1, 10), "sold"), (date(2026, 1, 1), "sold")):
                session.add(Listing(user_id=1, chat_id=-1, status=status, fingerprint="x",
                                    offer_date=day, fields={"brand": "HP", "price": 100}))
            await session.commit()
            result = await build_stats(session, date(2026, 1, 10), 7)
        await engine.dispose()
        return result

    result = asyncio.run(go())
    assert result["totals"]["listings"] == 1
    assert result["totals"]["sold_value"] == 100
    assert len(result["daily"]) == 7
