# Raspberry Pi code

This folder runs on the Raspberry Pi, not on the website server.

- `test_all.py` checks every part is wired up correctly.
- `plant_pi.py` is the plant monitor itself. It sends readings to the website over MQTT and shows the website's answer on the LEDs.

## Wiring

Pin numbers are BCM (GPIO) numbers. Change them in `config.py` if you use different pins.

| Part | Connect to |
|------|------------|
| DHT11 data pin | GPIO4 (with a 10 kΩ pull-up to 3.3 V if your DHT11 is not on a small board) |
| DHT11 VCC / GND | 3.3 V / GND |
| ADC module SDA / SCL | GPIO2 (SDA) / GPIO3 (SCL) |
| ADC module VCC / GND | 3.3 V / GND |
| Photoresistor | ADC input A0, with a 10 kΩ resistor from A0 to GND |
| Green LED | GPIO17, through a 220 Ω resistor |
| Red LED | GPIO27, through a 220 Ω resistor |
| Active buzzer | GPIO22 |

## Setup on the Pi

1. Turn on I2C: `sudo raspi-config` → Interface Options → I2C → Yes, then reboot.
2. Check the ADC is found: `i2cdetect -y 1` should show `48` or `4b`.
3. Install the libraries. `--system-site-packages` lets the venv use the gpiozero that comes with Raspberry Pi OS:
   ```
   sudo apt install python3-venv python3-gpiozero
   python3 -m venv --system-site-packages venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
4. Copy `.env.example` to `.env` and fill it in:
   - `MQTT_HOST`: the laptop's IP address while testing at home (run `ipconfig` on the laptop), or `plantmonitor.garden` for the AWS server
   - `MQTT_PORT` and `MQTT_TLS`: `1883` and `false` at home, `8883` and `true` for AWS (encrypted)
   - `MQTT_PASSWORD`: the password given to the `plant_pi` user with `mosquitto_passwd`

## Run

Check the wiring first:
```
python3 test_all.py
```

Then start the plant monitor:
```
python3 plant_pi.py
```

Every 10 seconds it reads the sensors and publishes them on `plant/readings`. The website saves them and answers on `plant/status`:

| Website says | LEDs |
|--------------|------|
| `ok` | Green on |
| `alert` | Red on, buzzer beeps 3 times |
| nothing yet | Both off |

The test buttons on the dashboard arrive on `plant/commands`: the buzzer sounds for 1 second, or the red or green LED blinks 3 times.

Press Ctrl+C to stop. The website then shows the Pi as offline. If the Pi loses power or Wi-Fi, the broker's "last will" message does the same.

If the light reading goes up when you cover the photoresistor, set `INVERT_LIGHT = True` in `config.py`.

## Start on boot

[`plant-monitor.service`](plant-monitor.service) makes the Pi start `plant_pi.py` by itself when it turns on, and restart it if it stops:
```
sudo cp plant-monitor.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now plant-monitor
```

Check it is running with `systemctl status plant-monitor`, and see its output with `journalctl -u plant-monitor -f`.
Stop it with `sudo systemctl stop plant-monitor` before running `python3 plant_pi.py` by hand.
