"""The website's link to the Raspberry Pi through the MQTT broker (Mosquitto).

Topics:
  plant/readings   Pi -> website   {"temperature": 21.5, "humidity": 48.0, "light": 63.2}
  plant/status     website -> Pi   {"state": "ok" | "alert", "problems": [...]}  (retained)
  plant/commands   website -> Pi   {"id": 7, "action": "buzzer"}
  plant/pi/online  Pi -> website   "online" or "offline"  (retained, "offline" is the Pi's last will)

paho-mqtt runs its own network thread. Messages that need the database are handed
back to FastAPI's event loop with asyncio.run_coroutine_threadsafe.
"""
import asyncio
import json
import logging
import secrets

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from pydantic import ValidationError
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

_client: mqtt.Client | None = None
_loop: asyncio.AbstractEventLoop | None = None
# True / False once the Pi has said it is online or offline, None if we have not heard yet
pi_online: bool | None = None


def is_enabled() -> bool:
    return bool(settings.mqtt_password and settings.mqtt_password.get_secret_value())


def is_connected() -> bool:
    return _client is not None and _client.is_connected()


# Send a message. Returns True if it was handed to the broker
def publish(topic: str, message: dict, retain: bool = False) -> bool:
    if not is_connected():
        return False
    info = _client.publish(topic, json.dumps(message), qos=1, retain=retain)
    return info.rc == mqtt.MQTT_ERR_SUCCESS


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


# Save the readings from one message, then tell the Pi if the plant is OK or needs attention
async def save_readings(payload: bytes) -> None:
    try:
        message = SensorMessage.model_validate_json(payload)
    except ValidationError as error:
        log.warning("MQTT: ignored a bad reading message: %s", error.errors()[0]["msg"])
        return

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


def _log_errors(future) -> None:
    if future.exception():
        log.error("MQTT: could not save readings: %r", future.exception())


# ----- paho-mqtt callbacks (these run in paho's thread) -----

def _on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        # Wrong username or password, or the broker refused us
        log.error("MQTT: broker refused the connection: %s", reason_code)
        return
    log.info("MQTT: connected to %s:%s", settings.mqtt_host, settings.mqtt_port)
    client.subscribe([(READINGS_TOPIC, 1), (PI_ONLINE_TOPIC, 1)])


def _on_disconnect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        log.warning("MQTT: lost the connection (%s), trying again...", reason_code)
    else:
        log.info("MQTT: disconnected")


def _on_message(client, userdata, msg):
    global pi_online
    if msg.topic == PI_ONLINE_TOPIC:
        pi_online = msg.payload == b"online"
        log.info("MQTT: Raspberry Pi is %s", msg.payload.decode(errors="replace"))
    elif msg.topic == READINGS_TOPIC and _loop is not None:
        future = asyncio.run_coroutine_threadsafe(save_readings(msg.payload), _loop)
        future.add_done_callback(_log_errors)


# ----- Start and stop (called from main.py's lifespan) -----

def start() -> None:
    global _client, _loop
    if not is_enabled():
        log.warning("MQTT: off, because MQTT_PASSWORD is not set in .env")
        return
    _loop = asyncio.get_running_loop()
    _client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=f"plant-website-{secrets.token_hex(3)}")
    _client.username_pw_set(settings.mqtt_username, settings.mqtt_password.get_secret_value())
    _client.on_connect = _on_connect
    _client.on_disconnect = _on_disconnect
    _client.on_message = _on_message
    _client.reconnect_delay_set(min_delay=1, max_delay=30)
    # connect_async + loop_start: does not block start-up, and keeps reconnecting if the broker is down
    _client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=30)
    _client.loop_start()


def stop() -> None:
    global _client
    if _client is not None:
        _client.disconnect()
        _client.loop_stop()
        _client = None
