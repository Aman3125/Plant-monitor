"""API routes for alerts, mounted at /api/alert. Every route needs a login.

Alerts are made by the server when a reading is outside the healthy range,
so there is no route to create or edit one.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import models
from auth import CurrentUser
from database import get_db
from schemas import AlertResponse

router = APIRouter()


# Alerts with their reading and its author loaded, newest first
def alerts_query():
    return (
        select(models.Alert)
        .options(selectinload(models.Alert.reading).selectinload(models.Reading.author))
        .order_by(models.Alert.date_timestamp.desc(), models.Alert.id.desc())
    )


# Get the newest alerts (50 unless another limit is asked for, at most 500)
@router.get("", response_model=list[AlertResponse])
async def get_alerts(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
):
    result = await db.execute(alerts_query().limit(limit))
    return result.scalars().all()
