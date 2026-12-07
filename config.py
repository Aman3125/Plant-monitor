"""Settings for the website, read from the .env file next to this file."""
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        env_file_encoding="utf-8",
    )

    # The key that signs login tokens. It must be set in .env, and is never printed
    secret_key: SecretStr
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    # Send the login cookie only over HTTPS. Set COOKIE_SECURE=true on AWS
    cookie_secure: bool = False

    # The MQTT broker (Mosquitto) that links the website to the Raspberry Pi.
    # MQTT stays off until MQTT_PASSWORD is set
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str = "website"
    mqtt_password: SecretStr | None = None
    # Readings that arrive over MQTT are saved under this website user
    mqtt_device_username: str = "plant_pi"


settings = Settings()
