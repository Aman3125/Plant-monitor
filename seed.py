"""Put some fake sensor readings in the database so the dashboard has something to show.

Run it once with:  python seed.py
Later, the Raspberry Pi will send real readings through MQTT instead.
"""
import asyncio
import os
import random
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

import models
from auth import hash_password
from database import AsyncSessionLocal, Base, engine
from sensor_limits import update_alert

# Password for the test user. Set PLANT_PI_PASSWORD to choose your own.
PLANT_PI_PASSWORD = os.environ.get("PLANT_PI_PASSWORD", "plantpi-test-1")


async def seed():
    # Make the tables if they do not exist yet
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Same fake numbers every time the script runs
    random.seed(1)

    async with AsyncSessionLocal() as db:
        # Stop if there is already data, so readings are not added twice
        if (await db.execute(select(models.Reading))).first():
            print("The database already has readings. Delete readings.db to start again.")
            return

        # Make the plant_pi test user that owns all the fake readings
        result = await db.execute(select(models.User).where(models.User.username == "plant_pi"))
        user = result.scalars().first()
        if not user:
            user = models.User(username="plant_pi", email="plantpi@example.com",
                               password_hash=hash_password(PLANT_PI_PASSWORD))
            db.add(user)
            await db.commit()
            await db.refresh(user)

        now = datetime.now(UTC)

        # Save a reading, with an alert if it is outside the healthy range
        def add_reading(sensor: str, value: float, when: datetime):
            reading = models.Reading(sensor=sensor, content=value, user_id=user.id, date_timestamp=when)
            update_alert(reading)
            db.add(reading)

        # 30 readings of each sensor, one every 10 minutes
        for i in range(30):
            when = now - timedelta(minutes=10 * (30 - i))
            add_reading("temperature", round(random.uniform(18, 26), 1), when)
            add_reading("humidity", round(random.uniform(45, 65), 1), when)
            # Light drops below the healthy range for half an hour, so there are some old alerts
            light = round(random.uniform(8, 15), 1) if 12 <= i <= 14 else round(random.uniform(40, 90), 1)
            add_reading("light", light, when)

        # One hot reading as the latest, so the dashboard shows an alert
        add_reading("temperature", 32.5, now)

        await db.commit()
        print(f"Added a user (plant_pi, password: {PLANT_PI_PASSWORD}) and fake readings.")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
