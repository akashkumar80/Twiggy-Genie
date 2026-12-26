import asyncio
import json
from sqlalchemy import func, select

from app.config import settings
from app.database import get_session_factory, init_db
from app.models import Dish, Restaurant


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

        for r in restaurants_data:
            obj = await session.get(Restaurant, r["id"])
            if obj is None:
                session.add(Restaurant(**r))
            else:
                for k, v in r.items():
                    setattr(obj, k, v)

        await session.flush()

        for d in dishes_data:
            obj = await session.get(Dish, d["id"])
            if obj is None:
                session.add(Dish(**d))
            else:
                for k, v in d.items():
                    setattr(obj, k, v)

        await session.commit()
        print(f"Seeded {len(restaurants_data)} restaurants and {len(dishes_data)} dishes into PostgreSQL.")


if __name__ == "__main__":
    asyncio.run(seed_database())
