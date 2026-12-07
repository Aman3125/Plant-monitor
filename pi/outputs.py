"""The LEDs and the buzzer on the plant monitor.

Green LED on  = the plant is happy.
Red LED on    = the plant needs attention (the buzzer beeps when this starts).
Both off      = no word from the website yet.
"""
import threading

from gpiozero import LED, Buzzer

import config


class Outputs:
    def __init__(self):
        self.green = LED(config.GREEN_LED_PIN)
        self.red = LED(config.RED_LED_PIN)
        self.buzzer = Buzzer(config.BUZZER_PIN)
        self.state = None  # "ok", "alert" or None
        # Stops a test command and a status change from using the LEDs at the same time
        self.lock = threading.Lock()

    def _show_state(self):
        self.green.value = self.state == "ok"
        self.red.value = self.state == "alert"

    def set_state(self, state: str):
        """Show "ok" (green) or "alert" (red, with 3 beeps when the alert starts)."""
        with self.lock:
            starting_alert = state == "alert" and self.state != "alert"
            self.state = state
            self._show_state()
        if starting_alert:
            self.buzzer.beep(on_time=0.2, off_time=0.2, n=3, background=True)

    def run_command(self, action: str):
        """Run a test command from the dashboard without blocking MQTT."""
        threading.Thread(target=self._run_command, args=(action,), daemon=True).start()

    def _run_command(self, action: str):
        with self.lock:
            if action == "buzzer":
                self.buzzer.beep(on_time=1, off_time=0, n=1, background=False)
            elif action in ("red_led", "green_led"):
                led = self.red if action == "red_led" else self.green
                other = self.green if action == "red_led" else self.red
                other.off()
                led.blink(on_time=0.3, off_time=0.3, n=3, background=False)
            # Go back to showing the plant's state
            self._show_state()

    def close(self):
        for device in (self.green, self.red, self.buzzer):
            device.close()
