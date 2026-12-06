"""Password hashing, login tokens and finding the logged-in user."""
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import models
from config import settings
from database import get_db

password_hash = PasswordHash.recommended()

# API requests must send the token from /api/user/token as "Authorization: Bearer <token>"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/user/token")

# Name of the cookie that keeps a browser logged in to the website pages
COOKIE_NAME = "access_token"

# Checked when the username does not exist, so a wrong username takes as
# long as a wrong password and cannot be guessed from the response time.
DUMMY_HASH = password_hash.hash("not-a-real-password")


# Turn a password into an Argon2 hash before saving it
def hash_password(password: str) -> str:
    return password_hash.hash(password)


# Check a typed password against the saved hash
def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


# Make a login token. "sub" holds the user id, so it still works if the username changes
def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
    to_encode.update({"exp": datetime.now(UTC) + expires_delta})
    return jwt.encode(to_encode, settings.secret_key.get_secret_value(), algorithm=settings.algorithm)


# Read the user id back out of a token
def verify_access_token(token: str) -> str | None:
    """Return the user id in a token, or None if it is fake or has expired."""
    try:
        payload = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.algorithm],
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError:
        return None
    return payload.get("sub")


# Find the user a token belongs to, or None if the token is missing, fake or expired
async def get_user_from_token(token: str | None, db: AsyncSession) -> models.User | None:
    user_id = verify_access_token(token) if token else None
    try:
        user_id_int = int(user_id)
    except (TypeError, ValueError):
        return None
    result = await db.execute(select(models.User).where(models.User.id == user_id_int))
    return result.scalars().first()


# Find the logged-in user from the token sent with an API request
async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> models.User:
    user = await get_user_from_token(token, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not logged in, or the login has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


# Add "current_user: CurrentUser" to an API route to make it need a login
CurrentUser = Annotated[models.User, Depends(get_current_user)]


# Raised when someone who is not logged in opens a website page.
# main.py turns it into a redirect to the login page
class LoginRequired(Exception):
    pass


# Find the logged-in user from the login cookie sent by the browser.
# The cookie is only used to show pages; changing data always needs the Bearer token
async def get_page_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> models.User:
    user = await get_user_from_token(request.cookies.get(COOKIE_NAME), db)
    if not user:
        raise LoginRequired
    return user


# Add "current_user: PageUser" to a web page to make it need a login
PageUser = Annotated[models.User, Depends(get_page_user)]
