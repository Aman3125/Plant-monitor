"""The website's link to the Raspberry Pi through the MQTT broker (Mosquitto), using fastapi-mqtt.

Topics:
  plant/readings   Pi -> website   {"temperature": 21.5, "humidity": 48.0, "light": 63.2}
  plant/status     website -> Pi   {"state": "ok" | "alert", "problems": [...]}  (retained)
  plant/commands   website -> Pi   {"id": 7, "action": "buzzer"}
  plant/pi/online  Pi -> website   "online" or "offline"  (retained, "offline" is the Pi's last will)
"""
import asyncio
import json
import logging
import secrets

from fastapi_mqtt import FastMQTT, MQTTConfig
from sqlalchemy import select

import models
from auth import hash_password
from config import settings
from database import AsyncSessionLocal
from schemas import SensorMessage
from sensor_limits import get_status, update_alert

log = logging.getLogger("uvicorn.error")

READINGS_TOPIC = "plant/readings"
STATUS_TOPIC = "plant/status"
COMMANDS_TOPIC = "plant/commands"
PI_ONLINE_TOPIC = "plant/pi/online"

# True / False once the Pi has said it is online or offline, None if we have not heard yet
pi_online: bool | None = None

# The website logs in to the broker as the "website" MQTT user
mqtt_config = MQTTConfig(
    host=settings.mqtt_host,
    port=settings.mqtt_port,
    username=settings.mqtt_username,
    password=settings.mqtt_password.get_secret_value() if settings.mqtt_password else None,
    keepalive=30,
)
mqtt = FastMQTT(config=mqtt_config, client_id=f"plant-website-{secrets.token_hex(3)}")


def is_enabled() -> bool:
    return bool(settings.mqtt_password and settings.mqtt_password.get_secret_value())


def is_connected() -> bool:
    return is_enabled() and mqtt.client.is_connected


# Send a message. Returns True if it was handed to the broker
def publish(topic: str, message: dict, retain: bool = False) -> bool:
    if not is_connected():
        return False
    mqtt.publish(topic, json.dumps(message), qos=1, retain=retain)
    return True


# ----- Messages from the Pi -----

# Find the website user that owns the Pi's readings, or make it.
# It gets a random password nobody knows, so nobody can log in as it
async def get_device_user(db) -> models.User:
    result = await db.execute(select(models.User).where(models.User.username == settings.mqtt_device_username))
    user = result.scalars().first()
    if not user:
        user = models.User(
            username=settings.mqtt_device_username,
            email=f"{settings.mqtt_device_username}@device.local",
            password_hash=hash_password(secrets.token_urlsafe(32)),
        )
        db.add(user)
        await db.flush()
    return user


# Save the readings from one message, then tell the Pi if the plant is OK or needs attention.
# fastapi-mqtt checks the message against SensorMessage first, and skips it if it does not fit
@mqtt.subscribe(READINGS_TOPIC, qos=1)
async def readings_handler(message: SensorMessage):
    values = {name: value for name, value in message.model_dump().items() if value is not None}
    if not values:
        return

    async with AsyncSessionLocal() as db:
        user = await get_device_user(db)
        for sensor, value in values.items():
            reading = models.Reading(sensor=sensor, content=value, user_id=user.id)
            update_alert(reading)
            db.add(reading)
        await db.commit()

    problems = [
        f"{sensor} {get_status(sensor, value).lower()}"
        for sensor, value in values.items()
        if get_status(sensor, value) != "OK"
    ]
    # Retained, so the Pi gets the latest state as soon as it reconnects
    publish(STATUS_TOPIC, {"state": "alert" if problems else "ok", "problems": problems}, retain=True)


# The Pi says "online" when it connects. The broker sends "offline" for it if it disappears
@mqtt.subscribe(PI_ONLINE_TOPIC, qos=1)
async def pi_online_handler(client, topic, payload, qos, properties):
    global pi_online
    pi_online = payload == b"online"
    log.info("MQTT: Raspberry Pi is %s", payload.decode(errors="replace"))


@mqtt.on_connect()
def connect_handler(client, flags, rc, properties):
    log.info("MQTT: connected to %s:%s", settings.mqtt_host, settings.mqtt_port)


# ----- Start and stop (called from main.py's lifespan) -----

# Keep trying to connect, in case the broker is not running yet (e.g. it starts after the website)
async def connect_until_ready() -> None:
    while True:
        try:
            await mqtt.mqtt_startup()
            return
        except Exception as error:
            log.warning("MQTT: could not connect to %s:%s (%s), trying again in 5 s",
                        settings.mqtt_host, settings.mqtt_port, error)
            await asyncio.sleep(5)


_connect_task: asyncio.Task | None = None


def start() -> None:
    global _connect_task
    if not is_enabled():
        log.warning("MQTT: off, because MQTT_PASSWORD is not set in .env")
        return
    # Runs in the background, so the website starts even if the broker is down
    _connect_task = asyncio.create_task(connect_until_ready())


async def stop() -> None:
    if _connect_task is not None:
        _connect_task.cancel()
    if is_connected():
        await mqtt.mqtt_shutdown()
