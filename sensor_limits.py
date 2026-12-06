"""The healthy range for each sensor, and the alerts made when a reading is outside it."""
from datetime import UTC, datetime

import models

# The sensors on the plant monitor, with the range that is healthy for the plant.
# Keep the names the same as SensorName in schemas.py
SENSORS = {
    "temperature": {"unit": "°C", "low": 10, "high": 30},
    "humidity": {"unit": "%", "low": 30, "high": 80},
    "light": {"unit": "%", "low": 20, "high": 100},
}


# Compare a reading with the healthy range: "Too low", "Too high" or "OK"
def get_status(sensor: str, value: float) -> str:
    limits = SENSORS[sensor]
    if value < limits["low"]:
        return "Too low"
    if value > limits["high"]:
        return "Too high"
    return "OK"


# Give a reading an alert when it is out of range, and remove it when it is back in range.
# Call this whenever a reading is made or changed. reading.alert must already be loaded
def update_alert(reading: models.Reading) -> None:
    status = get_status(reading.sensor, reading.content)
    if status == "OK":
        reading.alert = None  # delete-orphan deletes the old alert
    elif reading.alert:
        reading.alert.status = status
    else:
        reading.alert = models.Alert(
            status=status,
            # The alert has the same time as the reading that caused it
            date_timestamp=reading.date_timestamp or datetime.now(UTC),
        )
