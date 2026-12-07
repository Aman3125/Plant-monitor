from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.exceptions import HTTPException as StarletteHTTPException

import models
import mqtt_client
from auth import COOKIE_NAME, LoginRequired, PageUser, get_user_from_token
from database import Base, engine, get_db
from routers import alert, command, reading, user
from routers.alert import alerts_query
from routers.command import commands_query
from sensor_limits import SENSORS, get_status

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"


# Runs when the server starts and stops
@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Start-up: make the database tables if they do not exist yet
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Connect to the MQTT broker to talk to the Raspberry Pi
    mqtt_client.start()
    yield
    # Shut-down: disconnect from MQTT and close the database connections
    await mqtt_client.stop()
    await engine.dispose()


app = FastAPI(lifespan=lifespan)

# Serve the CSS from /static and the HTML pages from the templates folder
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# The JSON API lives in the routers folder
app.include_router(user.router, prefix="/api/user", tags=["user"])
app.include_router(reading.router, prefix="/api/reading", tags=["reading"])
app.include_router(alert.router, prefix="/api/alert", tags=["alert"])
app.include_router(command.router, prefix="/api/command", tags=["command"])

# How many points each history chart on the dashboard shows
CHART_POINTS = 100

# Turn a time into milliseconds for the charts. SQLite drops the time zone, so treat it as UTC
def to_milliseconds(when: datetime) -> int:
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return int(when.timestamp() * 1000)


# Readings with their author loaded, newest first.
# selectinload is needed because async sessions cannot load reading.author later
def readings_query():
    return (
        select(models.Reading)
        .options(selectinload(models.Reading.author))
        .order_by(models.Reading.date_timestamp.desc(), models.Reading.id.desc())
    )


# Shared code that builds the table page for any one sensor
async def render_sensor_table(request: Request, db: AsyncSession, sensor_name: str, current_user: models.User):
    """Show every reading for one sensor in a table, with a short summary on top."""
    info = SENSORS[sensor_name]
    result = await db.execute(readings_query().where(models.Reading.sensor == sensor_name))
    readings = result.scalars().all()
    rows = [{"reading": r, "status": get_status(sensor_name, r.content)} for r in readings]

    summary = None
    if readings:
        values = [r.content for r in readings]
        summary = {
            "latest": values[0],
            "lowest": min(values),
            "highest": max(values),
            "average": sum(values) / len(values),
        }

    return templates.TemplateResponse(
        request,
        "sensor_table.html",
        {
            "sensor": sensor_name,
            "info": info,
            "rows": rows,
            "summary": summary,
            "title": sensor_name.capitalize(),
            "current_user": current_user,
        },
    )


# ----- Web pages -----

# The dashboard: latest value of each sensor, history charts, alerts, test buttons
# and the 20 newest readings
@app.get("/", include_in_schema=False, name="home")
@app.get("/sensor_readings", include_in_schema=False, name="sensor_readings")
async def home(request: Request, current_user: PageUser, db: Annotated[AsyncSession, Depends(get_db)]):
    # Latest reading for each sensor
    latest = []
    for name, info in SENSORS.items():
        result = await db.execute(readings_query().where(models.Reading.sensor == name).limit(1))
        reading_row = result.scalars().first()
        latest.append({
            "sensor": name,
            "unit": info["unit"],
            "reading": reading_row,
            "status": get_status(name, reading_row.content) if reading_row else "No data",
        })

    # The newest readings of each sensor for the history charts, oldest first
    chart_data = {}
    for name, info in SENSORS.items():
        result = await db.execute(readings_query().where(models.Reading.sensor == name).limit(CHART_POINTS))
        points = [[to_milliseconds(r.date_timestamp), r.content] for r in reversed(result.scalars().all())]
        chart_data[name] = {"unit": info["unit"], "low": info["low"], "high": info["high"], "points": points}

    # The 5 newest alerts and the 5 newest test commands
    recent_alerts = (await db.execute(alerts_query().limit(5))).scalars().all()
    recent_commands = (await db.execute(commands_query().limit(5))).scalars().all()

    # The 20 newest readings from all sensors
    result = await db.execute(readings_query().limit(20))
    sensor_readings = result.scalars().all()
    return templates.TemplateResponse(
        request,
        "home.html",
        {
            "latest": latest,
            "chart_data": chart_data,
            "recent_alerts": recent_alerts,
            "recent_commands": recent_commands,
            "mqtt_connected": mqtt_client.is_connected(),
            "pi_online": mqtt_client.pi_online,
            "sensor_readings": sensor_readings,
            "sensors": SENSORS,
            "title": "Plant Monitor",
            "current_user": current_user,
        },
    )


# Every alert, newest first
@app.get("/alerts", include_in_schema=False, name="alerts_page")
async def alerts_page(request: Request, current_user: PageUser, db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(alerts_query())
    return templates.TemplateResponse(
        request,
        "alerts.html",
        {"alerts": result.scalars().all(), "sensors": SENSORS, "title": "Alerts", "current_user": current_user},
    )


# One page per sensor, each using render_sensor_table()
@app.get("/sensor/temperature", include_in_schema=False, name="temperature_page")
async def temperature_page(request: Request, current_user: PageUser, db: Annotated[AsyncSession, Depends(get_db)]):
    return await render_sensor_table(request, db, "temperature", current_user)


@app.get("/sensor/humidity", include_in_schema=False, name="humidity_page")
async def humidity_page(request: Request, current_user: PageUser, db: Annotated[AsyncSession, Depends(get_db)]):
    return await render_sensor_table(request, db, "humidity", current_user)


@app.get("/sensor/light", include_in_schema=False, name="light_page")
async def light_page(request: Request, current_user: PageUser, db: Annotated[AsyncSession, Depends(get_db)]):
    return await render_sensor_table(request, db, "light", current_user)


# Page for one single reading
@app.get("/sensor_reading/{sensor_reading_id}", include_in_schema=False)
async def sensor_reading_page(
    request: Request, sensor_reading_id: int, current_user: PageUser, db: Annotated[AsyncSession, Depends(get_db)]
):
    result = await db.execute(readings_query().where(models.Reading.id == sensor_reading_id))
    sensor_reading = result.scalars().first()
    if sensor_reading:
        return templates.TemplateResponse(
            request,
            "sensor_reading.html",
            {
                "sensor_reading": sensor_reading,
                "unit": SENSORS[sensor_reading.sensor]["unit"],
                "status": get_status(sensor_reading.sensor, sensor_reading.content),
                "title": sensor_reading.sensor[:50],
                "current_user": current_user,
            },
        )
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sensor reading not found")


# Page listing every reading sent by one user
@app.get("/user/{user_id}/readings", include_in_schema=False, name="user_readings")
async def user_readings_page(
    request: Request, user_id: int, current_user: PageUser, db: Annotated[AsyncSession, Depends(get_db)]
):
    result = await db.execute(select(models.User).where(models.User.id == user_id))
    page_user = result.scalars().first()
    if not page_user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    result = await db.execute(readings_query().where(models.Reading.user_id == user_id))
    readings = result.scalars().all()
    return templates.TemplateResponse(
        request,
        "user_readings.html",
        {"readings": readings, "user": page_user, "sensors": SENSORS, "title": f"{page_user.username}'s Readings",
         "current_user": current_user},
    )


# ----- Login, register and account pages -----

# Login and register pages are open to everyone. Someone already logged in goes to the dashboard
@app.get("/login", include_in_schema=False, name="login_page")
async def login_page(request: Request, db: Annotated[AsyncSession, Depends(get_db)]):
    if await get_user_from_token(request.cookies.get(COOKIE_NAME), db):
        return RedirectResponse(request.url_for("home"), status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(request, "login.html", {"title": "Login"})


@app.get("/register", include_in_schema=False, name="register_page")
async def register_page(request: Request, db: Annotated[AsyncSession, Depends(get_db)]):
    if await get_user_from_token(request.cookies.get(COOKIE_NAME), db):
        return RedirectResponse(request.url_for("home"), status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(request, "register.html", {"title": "Register"})


# The account page: change your username or email, log out or delete your account
@app.get("/account", include_in_schema=False, name="account_page")
async def account_page(request: Request, current_user: PageUser):
    return templates.TemplateResponse(request, "account.html", {"title": "Account", "current_user": current_user})


# ----- Error handling -----

# Someone who is not logged in opened a page: send them to the login page
@app.exception_handler(LoginRequired)
async def login_required_handler(request: Request, exception: LoginRequired):
    return RedirectResponse(request.url_for("login_page"), status_code=status.HTTP_303_SEE_OTHER)


# Errors like 404: the API gets FastAPI's normal JSON, web pages get the error.html page
@app.exception_handler(StarletteHTTPException)
async def general_http_exception_handler(request: Request, exception: StarletteHTTPException):
    if request.url.path.startswith("/api"):
        # Keeps headers such as WWW-Authenticate on 401 errors
        return await http_exception_handler(request, exception)
    message = (
        exception.detail
        if exception.detail
        else "An error occurred. Please check your request and try again"
    )
    return templates.TemplateResponse(
        request,
        "error.html",
        {
            "status_code": exception.status_code,
            "title": exception.status_code,
            "message": message,
        },
        status_code=exception.status_code,
    )


# Bad input (422): the API gets the details as JSON, web pages get a friendly message
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exception: RequestValidationError):
    if request.url.path.startswith("/api"):
        return await request_validation_exception_handler(request, exception)
    return templates.TemplateResponse(
        request,
        "error.html",
        {
            "status_code": status.HTTP_422_UNPROCESSABLE_CONTENT,
            "title": status.HTTP_422_UNPROCESSABLE_CONTENT,
            "message": "Invalid request. Please check your input and try again",
        },
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )
