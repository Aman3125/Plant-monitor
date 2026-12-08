"""Main program for the Raspberry Pi plant monitor.

Every 10 seconds it reads the sensors and publishes them to the website over MQTT.
The website answers on plant/status, and this program shows it on the LEDs:
green = OK, red + 3 beeps = the plant needs attention.
It also runs the test commands sent from the dashboard buttons.

Run it on the Pi with:  python3 plant_pi.py
Stop it with Ctrl+C.
"""
import json
import time
from datetime import datetime

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

import config
from outputs import Outputs
from sensors import Sensors


def make_client(outputs: Outputs) -> mqtt.Client:
    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id="plant-pi")
    client.username_pw_set(config.MQTT_USERNAME, config.MQTT_PASSWORD)
    # If the Pi loses power or Wi-Fi, the broker tells the website it is offline
    client.will_set(config.ONLINE_TOPIC, "offline", qos=1, retain=True)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    # On AWS: encrypt the connection, and check the broker's certificate is real
    if config.MQTT_TLS:
        client.tls_set()

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"MQTT: broker refused the connection: {reason_code}. Check MQTT_USERNAME and MQTT_PASSWORD in .env")
            return
        print(f"MQTT: connected to {config.MQTT_HOST}:{config.MQTT_PORT}")
        client.publish(config.ONLINE_TOPIC, "online", qos=1, retain=True)
        client.subscribe([(config.STATUS_TOPIC, 1), (config.COMMANDS_TOPIC, 1)])

    def on_disconnect(client, userdata, flags, reason_code, properties):
        print(f"MQTT: disconnected ({reason_code}), trying again...")

    def on_message(client, userdata, msg):
        try:
            message = json.loads(msg.payload)
        except ValueError:
            print(f"MQTT: ignored a message that is not JSON on {msg.topic}")
            return
        if msg.topic == config.STATUS_TOPIC:
            state = message.get("state")
            if state in ("ok", "alert"):
                problems = ", ".join(message.get("problems", [])) or "none"
                print(f"Website says: {state.upper()} (problems: {problems})")
                outputs.set_state(state)
        elif msg.topic == config.COMMANDS_TOPIC:
            action = message.get("action")
            if action in ("buzzer", "red_led", "green_led"):
                print(f"Test command from the dashboard: {action}")
                outputs.run_command(action)

    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    return client


def main():
    if not config.MQTT_PASSWORD:
        raise SystemExit("Set MQTT_PASSWORD in pi/.env first (copy .env.example to .env).")

    sensors = Sensors()
    outputs = Outputs()
    client = make_client(outputs)
    # connect_async + loop_start: keeps trying in the background if the broker is not up yet
    client.connect_async(config.MQTT_HOST, config.MQTT_PORT, keepalive=30)
    client.loop_start()
    print(f"Plant monitor started. ADC chip: {sensors.adc.chip}. Reading every {config.READ_INTERVAL_SECONDS} s.")

    try:
        while True:
            readings = sensors.read_all()
            now = datetime.now().strftime("%H:%M:%S")
            print(f"[{now}] temperature={readings['temperature']} °C  "
                  f"humidity={readings['humidity']} %  light={readings['light']} %")
            if client.is_connected():
                client.publish(config.READINGS_TOPIC, json.dumps(readings), qos=1)
            else:
                print("  (not connected to MQTT, reading not sent)")
            time.sleep(config.READ_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        print("\nStopping.")
    finally:
        # Say goodbye properly, so the website shows the Pi as offline straight away
        client.publish(config.ONLINE_TOPIC, "offline", qos=1, retain=True).wait_for_publish(timeout=2)
        client.disconnect()
        client.loop_stop()
        outputs.close()
        sensors.close()


if __name__ == "__main__":
    main()
