"""API routes for test commands, mounted at /api/command. Every route needs a login.

A command is saved when someone presses a test button on the dashboard,
then sent to the Raspberry Pi on the plant/commands MQTT topic.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import models
import mqtt_client
from auth import CurrentUser
from database import get_db
from schemas import CommandCreate, CommandResponse

router = APIRouter()


# Commands with their author loaded, newest first
def commands_query():
    return (
        select(models.Command)
        .options(selectinload(models.Command.author))
        .order_by(models.Command.date_timestamp.desc(), models.Command.id.desc())
    )


# Get the newest commands (20 unless another limit is asked for, at most 200)
@router.get("", response_model=list[CommandResponse])
async def get_commands(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
):
    result = await db.execute(commands_query().limit(limit))
    return result.scalars().all()


# Save a test command, e.g. {"action": "buzzer"}, and send it to the Pi
@router.post("", response_model=CommandResponse, status_code=status.HTTP_201_CREATED)
async def create_command(command: CommandCreate, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    new_command = models.Command(action=command.action, user_id=current_user.id)
    db.add(new_command)
    await db.commit()
    # Marked as sent only if the broker took it. Otherwise it stays "Waiting for Pi"
    if mqtt_client.publish(mqtt_client.COMMANDS_TOPIC, {"id": new_command.id, "action": new_command.action}):
        new_command.sent = True
        await db.commit()
    await db.refresh(new_command, attribute_names=["author"])
    return new_command
