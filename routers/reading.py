"""API routes for sensor readings, mounted at /api/reading. Every route needs a login.

Saving or changing a reading also saves or removes its alert.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import models
from auth import CurrentUser
from database import get_db
from schemas import ReadingCreate, ReadingResponse, ReadingUpdate
from sensor_limits import update_alert

router = APIRouter()


# Find a reading the logged-in user owns, or stop with 404 / 403.
# Its alert is loaded too, so update_alert() can change it
async def get_own_reading(reading_id: int, current_user: models.User, db: AsyncSession) -> models.Reading:
    result = await db.execute(
        select(models.Reading)
        .where(models.Reading.id == reading_id)
        .options(selectinload(models.Reading.alert))
    )
    reading = result.scalars().first()
    if not reading:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reading not found")
    if reading.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only change your own readings")
    return reading


# Get all readings, newest first
@router.get("", response_model=list[ReadingResponse])
async def get_sensor_readings(current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(
        select(models.Reading)
        .options(selectinload(models.Reading.author))
        .order_by(models.Reading.date_timestamp.desc(), models.Reading.id.desc())
    )
    return result.scalars().all()


# Get one reading by its id
@router.get("/{reading_id}", response_model=ReadingResponse)
async def get_sensor_reading(reading_id: int, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(
        select(models.Reading)
        .where(models.Reading.id == reading_id)
        .options(selectinload(models.Reading.author))
    )
    reading = result.scalars().first()
    if reading:
        return reading
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reading not found")


# Save a new reading (this is what the Raspberry Pi will call)
@router.post("", response_model=ReadingResponse, status_code=status.HTTP_201_CREATED)
async def create_reading(reading: ReadingCreate, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    # The reading belongs to whoever is logged in, not to a user_id sent in the request
    new_reading = models.Reading(
        sensor=reading.sensor,
        content=reading.content,
        user_id=current_user.id,
    )
    update_alert(new_reading)
    db.add(new_reading)
    await db.commit()
    await db.refresh(new_reading, attribute_names=["author"])
    return new_reading


# Replace every field of a reading
@router.put("/{reading_id}", response_model=ReadingResponse)
async def update_reading_full(
    reading_id: int,
    reading_data: ReadingCreate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    reading = await get_own_reading(reading_id, current_user, db)
    reading.sensor = reading_data.sensor
    reading.content = reading_data.content
    update_alert(reading)
    await db.commit()
    await db.refresh(reading, attribute_names=["author"])
    return reading


# Change only the fields that are sent
@router.patch("/{reading_id}", response_model=ReadingResponse)
async def update_reading_partial(
    reading_id: int,
    reading_data: ReadingUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    reading = await get_own_reading(reading_id, current_user, db)
    for field, value in reading_data.model_dump(exclude_unset=True).items():
        if value is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{field} cannot be empty")
        setattr(reading, field, value)
    update_alert(reading)
    await db.commit()
    await db.refresh(reading, attribute_names=["author"])
    return reading


# Delete a reading (only the owner can)
@router.delete("/{reading_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_reading(reading_id: int, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    reading = await get_own_reading(reading_id, current_user, db)
    await db.delete(reading)
    await db.commit()
