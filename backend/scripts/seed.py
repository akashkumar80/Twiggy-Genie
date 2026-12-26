import asyncio
import json
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.core.database import get_session_factory, init_db
from app.models.entities import Dish, Restaurant


async def seed_database() -> None:
    await init_db()

    restaurants_path = settings.data_dir / "restaurants.json"
    dishes_path = settings.data_dir / "dishes.json"

    with restaurants_path.open("r", encoding="utf-8") as f:
        restaurants_data = json.load(f)
    with dishes_path.open("r", encoding="utf-8") as f:
        dishes_data = json.load(f)

    session_factory = get_session_factory()
    async with session_factory() as session:
        existing_restaurants = await session.scalar(select(func.count()).select_from(Restaurant))
        existing_dishes = await session.scalar(select(func.count()).select_from(Dish))

        if existing_restaurants == len(restaurants_data) and existing_dishes == len(dishes_data):
            print(f"Database already seeded ({existing_restaurants} restaurants, {existing_dishes} dishes).")
            return

        stmt_r = pg_insert(Restaurant).values(restaurants_data).on_conflict_do_nothing(index_elements=["id"])
        await session.execute(stmt_r)

        chunk_size = 500
        for i in range(0, len(dishes_data), chunk_size):
            chunk = dishes_data[i : i + chunk_size]
            stmt_d = pg_insert(Dish).values(chunk).on_conflict_do_nothing(index_elements=["id"])
            await session.execute(stmt_d)

        await session.commit()
        print(f"Seeded {len(restaurants_data)} restaurants and {len(dishes_data)} dishes into PostgreSQL.")


if __name__ == "__main__":
    asyncio.run(seed_database())
