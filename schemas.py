from __future__ import annotations
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, EmailStr
from datetime import datetime

# Keep this list the same as the SENSORS dictionary in sensor_limits.py
SensorName = Literal["temperature", "humidity", "light"]

# The parts on the Raspberry Pi that the dashboard test buttons can turn on
CommandAction = Literal["buzzer", "red_led", "green_led"]


# The data checks for requests and responses. FastAPI rejects anything that does not fit.

# Fields every reading has
class ReadingBase(BaseModel):
    sensor: SensorName
    content: float


# No user_id here: the reading is saved under the logged-in user
class ReadingCreate(ReadingBase):
    pass


# For PATCH: only the fields that are sent get changed
class ReadingUpdate(BaseModel):
    sensor: SensorName | None = None
    content: float | None = None


# What the API sends back for a reading, including who sent it
class ReadingResponse(ReadingBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    date_timestamp: datetime
    author: UserPublic


# Fields every user has
class UserBase(BaseModel):
    username: str = Field(min_length=3, max_length=20)
    email: EmailStr = Field(max_length=320)


class UserCreate(UserBase):
    password: str = Field(min_length=8, max_length=128)  # Password must be 8 to 128 characters


# What anyone logged in can see about a user (no email, never the password)
class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str


# What a user sees about their own account
class UserPrivate(UserPublic):
    email: EmailStr = Field(max_length=320)


# For PATCH: only the fields that are sent get changed
class UserUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=20)
    email: EmailStr | None = Field(default=None, max_length=320)


# What the API sends back for an alert, with the reading that caused it
class AlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str
    date_timestamp: datetime
    reading: ReadingResponse


# A test command from the dashboard
class CommandCreate(BaseModel):
    action: CommandAction


# What the API sends back for a command
class CommandResponse(CommandCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    sent: bool
    user_id: int
    date_timestamp: datetime
    author: UserPublic


# The message the Raspberry Pi publishes on plant/readings, e.g.
# {"temperature": 21.5, "humidity": 48.0, "light": 63.2}
# A value is null when that sensor could not be read. Values outside what the sensors can measure are rejected
class SensorMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")
    temperature: float | None = Field(default=None, ge=-40, le=80)
    humidity: float | None = Field(default=None, ge=0, le=100)
    light: float | None = Field(default=None, ge=0, le=100)


# What the login endpoint sends back
class Token(BaseModel):
    access_token: str
    token_type: str
