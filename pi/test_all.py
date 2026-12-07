"""Test every connection on the plant monitor.

Run all tests, one after the other:   python test_all.py
Run just one test:                    python test_all.py dht
                                      (adc, light, dht, green, red, buzzer, servo)

Pins used (BCM numbers, same as the wiring diagram):
  DHT11 data -> GPIO4    ADC -> I2C (SDA GPIO2, SCL GPIO3), light sensor on A0
  Green LED  -> GPIO17   Red LED -> GPIO27   Buzzer -> GPIO22   Servo -> GPIO18
"""
import sys
import time

DHT_PIN_NAME = "D4"      # GPIO4
GREEN_LED_PIN = 17
RED_LED_PIN = 27
BUZZER_PIN = 22
SERVO_PIN = 18
LIGHT_CHANNEL = 0        # photoresistor is on A0

results = {}             # test name -> (passed, note)
adc_info = {}            # filled in by the ADC test


def ask(question):
    return input(f"  {question} (y/n): ").strip().lower().startswith("y")


def record(name, passed, note=""):
    results[name] = (passed, note)
    print(f"  {'PASS' if passed else 'FAIL'} - {name} {note}\n")


# ---------------------------------------------------------------- ADC
def read_adc(bus, address, chip, channel):
    """Return a number from 0 to 255 from the ADC module."""
    if chip == "PCF8591":
        bus.write_byte(address, 0x40 | channel)
        bus.read_byte(address)  # first read is the old value, so throw it away
        return bus.read_byte(address)
    command = 0x84 | (((channel << 2 | channel >> 1) & 0x07) << 4)
    bus.write_byte(address, command)
    return bus.read_byte(address)


def test_adc():
    print("TEST: ADC module (I2C)")
    try:
        from smbus2 import SMBus
    except ImportError:
        return record("adc", False, "- smbus2 is not installed (pip install smbus2)")
    try:
        bus = SMBus(1)
    except FileNotFoundError:
        return record("adc", False, "- I2C is off. Run: sudo raspi-config nonint do_i2c 0  then reboot")
    for address, chip in ((0x48, "PCF8591"), (0x4B, "ADS7830")):
        try:
            bus.read_byte(address)
            adc_info.update(bus=bus, address=address, chip=chip)
            return record("adc", True, f"- found {chip} at {hex(address)}")
        except OSError:
            pass
    bus.close()
    record("adc", False, "- no ADC found. Check SDA/SCL wires and that I2C is on")


def test_light():
    print("TEST: Photoresistor (light sensor)")
    if not adc_info:
        return record("light", False, "- skipped, the ADC was not found")

    def light():
        raw = read_adc(adc_info["bus"], adc_info["address"], adc_info["chip"], LIGHT_CHANNEL)
        return round(raw / 255 * 100)

    input("  Point the sensor at the room light, then press Enter...")
    bright = light()
    print(f"  Light level now: {bright} %")
    input("  Now cover the photoresistor with your hand and press Enter...")
    dark = light()
    print(f"  Light level covered: {dark} %")
    if abs(bright - dark) >= 10:
        record("light", True, f"- value changed from {bright}% to {dark}%")
    else:
        record("light", False, "- value did not change. Check the 10K resistor from A0 to GND")


# ---------------------------------------------------------------- DHT11
def test_dht():
    print("TEST: DHT11 temperature and humidity")
    try:
        import adafruit_dht
        import board
    except ImportError:
        return record("dht", False, "- adafruit-circuitpython-dht is not installed")
    dht = adafruit_dht.DHT11(getattr(board, DHT_PIN_NAME))
    try:
        for attempt in range(1, 11):
            try:
                temperature, humidity = dht.temperature, dht.humidity
                if temperature is not None and humidity is not None:
                    return record("dht", True, f"- {temperature} C, {humidity} %")
            except RuntimeError:
                pass  # the DHT11 often fails a read, so just try again
            print(f"  Read failed, trying again ({attempt}/10)...")
            time.sleep(2)
        record("dht", False, "- no reading. Check GPIO4 wire, 3.3V, GND and the 10K pull-up")
    finally:
        dht.exit()


# ---------------------------------------------------------------- outputs
def need_gpiozero(name):
    try:
        import gpiozero
        return gpiozero
    except ImportError:
        record(name, False, "- gpiozero is not installed (sudo apt install python3-gpiozero)")
        return None


def test_led(name, pin, colour):
    print(f"TEST: {colour} LED (GPIO{pin})")
    gz = need_gpiozero(name)
    if not gz:
        return
    led = gz.LED(pin)
    try:
        led.on()
        ok = ask(f"Is the {colour.upper()} LED on?")
        led.off()
        record(name, ok, "" if ok else "- check long leg (+), 220 ohm resistor and the wire")
    finally:
        led.close()


def test_buzzer():
    print(f"TEST: Active buzzer (GPIO{BUZZER_PIN})")
    gz = need_gpiozero("buzzer")
    if not gz:
        return
    buzzer = gz.Buzzer(BUZZER_PIN)
    try:
        input("  Press Enter to sound the buzzer for 1 second...")
        buzzer.on()
        time.sleep(1)
        buzzer.off()
        ok = ask("Did you hear it?")
        record("buzzer", ok, "" if ok else "- check + / - legs and that it is the ACTIVE buzzer")
    finally:
        buzzer.close()


def test_servo():
    print(f"TEST: Servo (GPIO{SERVO_PIN})")
    gz = need_gpiozero("servo")
    if not gz:
        return
    servo = gz.AngularServo(SERVO_PIN, min_angle=0, max_angle=180,
                            min_pulse_width=0.0005, max_pulse_width=0.0025)
    try:
        input("  Press Enter to move the servo (closed -> open -> closed)...")
        for angle in (0, 90, 180, 90, 0):
            print(f"  Moving to {angle} degrees")
            servo.angle = angle
            time.sleep(1)
        servo.detach()
        ok = ask("Did the servo arm move?")
        record("servo", ok, "" if ok else "- check red = 5V, brown = GND, orange = GPIO18")
    finally:
        servo.close()


TESTS = {
    "adc": test_adc,
    "light": test_light,
    "dht": test_dht,
    "green": lambda: test_led("green", GREEN_LED_PIN, "green"),
    "red": lambda: test_led("red", RED_LED_PIN, "red"),
    "buzzer": test_buzzer,
    "servo": test_servo,
}

if __name__ == "__main__":
    chosen = sys.argv[1:] or list(TESTS)
    if any(name not in TESTS for name in chosen):
        raise SystemExit(f"Unknown test. Choose from: {', '.join(TESTS)}")
    if "light" in chosen and "adc" not in chosen:
        chosen.insert(chosen.index("light"), "adc")  # the light test needs the ADC

    print("\nPlant monitor connection test\n" + "=" * 32 + "\n")
    try:
        for name in chosen:
            TESTS[name]()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        if adc_info:
            adc_info["bus"].close()

    print("SUMMARY\n" + "-" * 32)
    for name, (passed, note) in results.items():
        print(f"{'PASS' if passed else 'FAIL'}  {name:8} {note}")
    print("-" * 32)
    print("All connections work!" if results and all(p for p, _ in results.values())
          else "Fix the FAIL items, then run that test again, e.g.  python test_all.py servo")
