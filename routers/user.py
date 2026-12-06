"""API routes for user accounts, mounted at /api/user.

Register and login are open to everyone. Every other route needs a login.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import models
from auth import COOKIE_NAME, DUMMY_HASH, CurrentUser, create_access_token, hash_password, verify_password
from config import settings
from database import get_db
from schemas import ReadingResponse, Token, UserCreate, UserPrivate, UserPublic, UserUpdate

router = APIRouter()


# Stop with 400 if the username or email is already used (case ignored)
async def check_unique(db: AsyncSession, username: str | None = None, email: str | None = None):
    if username is not None:
        result = await db.execute(select(models.User).where(func.lower(models.User.username) == username.lower()))
        if result.scalars().first():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already exists")
    if email is not None:
        result = await db.execute(select(models.User).where(func.lower(models.User.email) == email.lower()))
        if result.scalars().first():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already exists")


# Register a new user (open to everyone, no token needed)
@router.post("", response_model=UserPrivate, status_code=status.HTTP_201_CREATED)
async def create_user(user: UserCreate, db: Annotated[AsyncSession, Depends(get_db)]):
    await check_unique(db, username=user.username, email=user.email)
    new_user = models.User(
        username=user.username,
        email=user.email.lower(),
        password_hash=hash_password(user.password),  # Save only the hash
    )
    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return new_user


# Log in with a username and password to get a token back.
# The token is also saved in a cookie so the browser can open the website pages
@router.post("/token", response_model=Token)
async def login(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(select(models.User).where(func.lower(models.User.username) == form_data.username.lower()))
    user = result.scalars().first()
    # Always check a hash, even for an unknown username, so both cases take the same time
    password_ok = verify_password(form_data.password, user.password_hash if user else DUMMY_HASH)
    # Do not say which one was wrong
    if not user or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token({"sub": str(user.id)})
    response.set_cookie(
        COOKIE_NAME,
        access_token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,  # JavaScript cannot read it, so a script injected into a page cannot steal it
        samesite="lax",  # Not sent with requests started by other websites
        secure=settings.cookie_secure,  # Only sent over HTTPS once COOKIE_SECURE=true
    )
    return Token(access_token=access_token, token_type="bearer")


# Log out of the website by deleting the login cookie
@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, httponly=True, samesite="lax", secure=settings.cookie_secure)


# Show who is logged in, with their email
@router.get("/me", response_model=UserPrivate)
async def get_me(current_user: CurrentUser):
    return current_user


# Get one user by their id (no email)
@router.get("/{user_id}", response_model=UserPublic)
async def get_user(user_id: int, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(select(models.User).where(models.User.id == user_id))
    user = result.scalars().first()
    if user:
        return user
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")


# Get all readings by one user, newest first
@router.get("/{user_id}/readings", response_model=list[ReadingResponse])
async def get_user_readings(user_id: int, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(select(models.User).where(models.User.id == user_id))
    if not result.scalars().first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    result = await db.execute(
        select(models.Reading)
        .where(models.Reading.user_id == user_id)
        .options(selectinload(models.Reading.author))
        .order_by(models.Reading.date_timestamp.desc(), models.Reading.id.desc())
    )
    return result.scalars().all()


# Change your own username or email
@router.patch("/{user_id}", response_model=UserPrivate)
async def update_user(
    user_id: int,
    user_update: UserUpdate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only change your own account")
    user = current_user
    new_username = user_update.username
    new_email = user_update.email
    # Only check names that are really changing, so saving the same name is not an error
    await check_unique(
        db,
        username=new_username if new_username and new_username.lower() != user.username.lower() else None,
        email=new_email if new_email and new_email.lower() != user.email.lower() else None,
    )
    if new_username is not None:
        user.username = new_username
    if new_email is not None:
        user.email = new_email.lower()
    await db.commit()
    await db.refresh(user)
    return user


# Delete your own account and all your readings
@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: int, current_user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    if user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You can only delete your own account")
    await db.delete(current_user)
    await db.commit()
