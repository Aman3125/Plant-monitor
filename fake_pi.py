"""Pretend to be the Raspberry Pi, to test MQTT without the hardware.

It logs in to the broker as the plant_pi MQTT user, sends random readings
every few seconds, and prints the status and test commands the website sends back.

Run it with:  python fake_pi.py <plant_pi MQTT password> [--hot]
  --hot   send a temperature that is too high, to test alerts
"""
import json
import random
import sys
import time

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

HOST, PORT = "localhost", 1883

if len(sys.argv) < 2:
    raise SystemExit(__doc__)
password = sys.argv[1]
hot = "--hot" in sys.argv

client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id="fake-pi")
client.username_pw_set("plant_pi", password)
client.will_set("plant/pi/online", "offline", qos=1, retain=True)


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(f"Broker refused the connection: {reason_code}")
        return
    print("Connected as plant_pi")
    client.publish("plant/pi/online", "online", qos=1, retain=True)
    client.subscribe([("plant/status", 1), ("plant/commands", 1)])


def on_message(client, userdata, msg):
    print(f"  <- {msg.topic}: {msg.payload.decode()}")


client.on_connect = on_connect
client.on_message = on_message
client.connect(HOST, PORT, keepalive=30)
client.loop_start()

try:
    while True:
        readings = {
            "temperature": round(random.uniform(33, 36) if hot else random.uniform(19, 25), 1),
            "humidity": round(random.uniform(45, 60), 1),
            "light": round(random.uniform(40, 80), 1),
        }
        client.publish("plant/readings", json.dumps(readings), qos=1)
        print(f"-> plant/readings: {readings}")
        time.sleep(5)
except KeyboardInterrupt:
    pass
finally:
    client.publish("plant/pi/online", "offline", qos=1, retain=True).wait_for_publish(timeout=2)
    client.disconnect()
    client.loop_stop()
