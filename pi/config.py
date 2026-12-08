"""Settings for the Raspberry Pi side of the plant monitor.

Pin numbers are BCM (GPIO) numbers, not the physical pin positions.
They match test_all.py and the wiring diagram.
The MQTT settings come from the .env file next to this file (copy .env.example).
"""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

# ----- Pins -----
# DHT11 temperature and humidity sensor (data pin)
DHT11_PIN = 4
# The ADC module is on the I2C bus (SDA = GPIO2, SCL = GPIO3)
I2C_BUS = 1
# ADC channel the photoresistor is connected to (A0 = 0)
LIGHT_ADC_CHANNEL = 0
# Set to True if the light reading goes UP when you cover the photoresistor
INVERT_LIGHT = False
# Outputs
GREEN_LED_PIN = 17
RED_LED_PIN = 27
BUZZER_PIN = 22

# How often to take a reading, in seconds
READ_INTERVAL_SECONDS = 10

# ----- MQTT -----
# The broker's address: your laptop's IP address for now, the AWS domain later
MQTT_HOST = os.environ.get("MQTT_HOST", "localhost")
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))
# true on AWS: the connection to the broker is encrypted with TLS (port 8883)
MQTT_TLS = os.environ.get("MQTT_TLS", "false").lower() == "true"
# The Pi logs in to the broker as the "plant_pi" user
MQTT_USERNAME = os.environ.get("MQTT_USERNAME", "plant_pi")
MQTT_PASSWORD = os.environ.get("MQTT_PASSWORD", "")

# Topics, the same as mqtt_client.py on the website
READINGS_TOPIC = "plant/readings"
STATUS_TOPIC = "plant/status"
COMMANDS_TOPIC = "plant/commands"
ONLINE_TOPIC = "plant/pi/online"
