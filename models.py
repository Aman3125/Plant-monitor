from __future__ import annotations

from datetime import UTC, datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base


# The user table: one row for each account
class User(Base):
    __tablename__ = "user"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    # Argon2 hash of the password, never the password itself
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    # All readings by this user. Deleting the user also deletes their readings
    readings: Mapped[list[Reading]] = relationship(back_populates="author",
                                                   cascade="all, delete-orphan")
    # All test commands sent by this user. Deleting the user also deletes them
    commands: Mapped[list[Command]] = relationship(back_populates="author",
                                                   cascade="all, delete-orphan")


# The reading table: one row for each value a sensor sends
class Reading(Base):
    __tablename__ = "reading"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # "temperature", "humidity" or "light"
    sensor: Mapped[str] = mapped_column(String(20), nullable=False)
    # The value measured, e.g. 22.5 for temperature
    content: Mapped[float] = mapped_column(Float, nullable=False)
    # The user (device) that sent the reading
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), nullable=False, index=True)
    # When the reading was saved, in UTC
    date_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                     default=lambda: datetime.now(UTC))
    # Lets a reading look up its user, e.g. reading.author.username
    author: Mapped[User] = relationship(back_populates="readings")
    # The alert for this reading, or None if the value was in the healthy range.
    # Deleting the reading also deletes its alert
    alert: Mapped[Alert | None] = relationship(back_populates="reading", uselist=False,
                                               cascade="all, delete-orphan")


# The alert table: one row for each reading that was outside the healthy range
class Alert(Base):
    __tablename__ = "alert"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # The reading that caused the alert (one alert per reading)
    reading_id: Mapped[int] = mapped_column(ForeignKey("reading.id"), nullable=False, unique=True)
    # "Too high" or "Too low"
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    # When the out-of-range reading was taken, in UTC
    date_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                     default=lambda: datetime.now(UTC), index=True)
    # Lets an alert look up its reading, e.g. alert.reading.sensor
    reading: Mapped[Reading] = relationship(back_populates="alert")


# The command table: one row each time someone presses a test button on the dashboard.
# Later the server will send these to the Raspberry Pi over MQTT
class Command(Base):
    __tablename__ = "command"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # "buzzer", "red_led" or "green_led"
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    # True once the command has been sent to the Raspberry Pi
    sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # The user who pressed the button
    user_id: Mapped[int] = mapped_column(ForeignKey("user.id"), nullable=False, index=True)
    # When the button was pressed, in UTC
    date_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                     default=lambda: datetime.now(UTC))
    author: Mapped[User] = relationship(back_populates="commands")
