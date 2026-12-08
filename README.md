# Plant Monitor

A smart plant monitor. A Raspberry Pi measures the **temperature**, **humidity** and **light** around a plant and sends the readings to a FastAPI website over **MQTT**. The website saves every reading, checks it against the plant's healthy range, and tells the Pi whether to show a green light or a red light and buzzer.

## The Idea

Plants need the right amount of light, warmth and moisture in the air. The monitor checks these **every ten seconds**:

- If the plant is too hot, too cold, too dry, too humid or too dark, the **red LED** comes on, the **buzzer** beeps three times, and the website saves an **alert**.
- If everything is fine, the **green LED** stays on.

| Sensor | Healthy range |
|--------|---------------|
| Temperature | 10–30 °C |
| Humidity | 30–80 % |
| Light | 20–100 % |

The ranges are set in [`sensor_limits.py`](sensor_limits.py).

## System Architecture

```mermaid
flowchart LR
    subgraph Pi["Raspberry Pi (at home)"]
        S["DHT11<br/>Photoresistor + ADC"] --> P["plant_pi.py"]
        P --> O["Green LED · Red LED<br/>Buzzer"]
    end
    subgraph AWS["AWS EC2 server · plantmonitor.garden"]
        N["Nginx<br/>HTTPS (Let's Encrypt)"]
        subgraph Docker["Docker Compose"]
            B["mosquitto<br/>MQTT broker"]
            W["fastapi_app<br/>FastAPI website"]
        end
        D[("SQLite database<br/>users · readings · alerts · commands<br/>passwords hashed (Argon2)<br/>file only owner can read<br/>on an encrypted EBS disk")]
        N -- "port 8000" --> W
        W <-->|"MQTT 1883<br/>inside Docker"| B
        W <--> D
    end
    P -- "plant/readings every 10 s<br/>MQTT over TLS, port 8883<br/>username + password, topic access list" --> B
    B -- "plant/status · plant/commands" --> P
    U["Browser<br/>login · dashboard"] -- "HTTPS, port 443<br/>login token in HttpOnly cookie" --> N
```

**In transit:** browser ↔ server uses HTTPS, and Pi ↔ broker uses MQTT over TLS. Both use the Let's Encrypt certificate. MQTT port 1883 is only used inside Docker on the server.
**At rest:** passwords are hashed, secrets are in `.env` files that are not committed, the database file can only be read by its owner, and the server's disk is encrypted.

1. The Pi reads the sensors and publishes one JSON message on `plant/readings`, for example `{"temperature": 21.5, "humidity": 48.0, "light": 63.2}`.
2. The website receives it from the broker, checks it, saves one row per sensor and makes an alert for any value out of range.
3. The website publishes `{"state": "ok"}` or `{"state": "alert", "problems": [...]}` on `plant/status`.
4. The Pi shows the state on the LEDs, and beeps when an alert starts.
5. A logged-in user sees the latest readings, a history chart for each sensor and recent alerts on the dashboard.
6. The test buttons on the dashboard send `{"action": "buzzer"}` (or `red_led` / `green_led`) on `plant/commands`, and the Pi runs it.

### MQTT topics

| Topic | From → To | Message |
|-------|-----------|---------|
| `plant/readings` | Pi → website | Sensor values every 10 seconds |
| `plant/status` | website → Pi | `ok` or `alert` with the problems. Retained, so the Pi gets it as soon as it reconnects |
| `plant/commands` | website → Pi | A test command from the dashboard |
| `plant/pi/online` | Pi → website | `online` / `offline`. Retained. `offline` is also the Pi's **last will**, sent by the broker if the Pi loses power or Wi-Fi |

## The Website

Built with **FastAPI**, Jinja templates and Bootstrap.

- **Login required:** nobody can see a page without registering and logging in.
- **Dashboard:**
  - The latest temperature, humidity and light, each marked OK, Too high or Too low
  - A history chart for each sensor, with the healthy range marked
  - Recent alerts
  - Buttons to test the buzzer and LEDs, and whether the Pi is online
- **Sensor pages:** a table of every reading for one sensor, with the latest, lowest, highest and average.
- **Alerts page:** every reading that was outside the healthy range.
- **Account page:** change your username or email, log out, or delete your account.
- **JSON API** at `/api` (see `/docs`), protected with login tokens.

### API

| Route | What it does |
|-------|--------------|
| `POST /api/user` | Register (open to everyone) |
| `POST /api/user/token` | Log in and get a token (open to everyone) |
| `POST /api/user/logout` | Log out of the website |
| `GET /api/user/me` | The logged-in user |
| `GET /api/user/{id}`, `PATCH`, `DELETE` | View a user, or change or delete your own account |
| `GET /api/user/{id}/readings` | Every reading by one user |
| `GET /api/reading`, `POST` | List readings, or add one |
| `GET /api/reading/{id}`, `PUT`, `PATCH`, `DELETE` | View one reading, or change or delete your own |
| `GET /api/alert` | The newest alerts |
| `GET /api/command`, `POST` | List test commands, or send one to the Pi |

Every route except register and login needs the header `Authorization: Bearer <token>`.

## Security

### Access to the website

- Passwords are hashed with **Argon2** before they are saved. The real password is never stored.
- Logging in gives a **JWT token** that expires after 30 minutes. It is signed with a secret key kept in `.env`, which is never committed.
- Login always checks a password hash, even for a username that does not exist, so a wrong username takes as long as a wrong password and cannot be guessed from the response time.
- The website pages use the token in an **HttpOnly, SameSite=Lax cookie**. JavaScript cannot read it, so a script injected into a page cannot steal it. With `COOKIE_SECURE=true` it is only sent over HTTPS.
- The **API only accepts the Bearer token, never the cookie**, so another website cannot make a logged-in browser change data (CSRF).
- Users can only change or delete their **own** readings and account. A user's email is only shown to that user.
- All input is checked with Pydantic, for example only the three sensor names are accepted.

### Access to the communication channels (MQTT)

- Mosquitto refuses anyone without a **username and password** (`allow_anonymous false`).
- The website and the Pi each have their **own login**. The password file stores them hashed and is not committed.
- An **access list** ([`mosquitto/acl.conf`](mosquitto/acl.conf)) lets each user use only the topics it needs. The Pi cannot send commands or read other readings, and the website cannot pretend to be the Pi.
- Readings outside what the sensors can measure, or that are not valid JSON, are ignored.

### Data in transit

- **Browser ↔ website:** HTTPS on AWS, with a Let's Encrypt certificate behind Nginx.
- **Pi ↔ broker ↔ website:** MQTT over TLS on port 8883 on AWS, so readings and commands are encrypted.

### Data at rest

- Passwords (website and MQTT) are stored only as hashes.
- Secrets (the JWT key and MQTT passwords) live in `.env` files that git ignores.
- The SQLite database is a file on the server that only its owner can read (permissions 600). The server's disk is an encrypted AWS EBS volume.

### The IoT device

- The Pi only makes outgoing connections to the broker. It does not run a web server or accept incoming connections apart from SSH.
- SSH uses a non-default username and password.
- The Pi's MQTT password is kept in `pi/.env`, not in the code.

## Hardware

| Part | Purpose | Pin (BCM) |
|------|---------|-----------|
| Raspberry Pi | Runs `plant_pi.py` | |
| DHT11 sensor | Temperature and humidity | GPIO4 |
| Photoresistor + 10 kΩ resistor | Light level | ADC input A0 |
| ADC module (ADS7830) | Turns the light reading into a number for the Pi | I2C: SDA GPIO2, SCL GPIO3 |
| Green LED + 220 Ω resistor | The plant is happy | GPIO17 |
| Red LED + 220 Ω resistor | The plant needs attention | GPIO27 |
| Active buzzer | Beeps when an alert starts | GPIO22 |
| Breadboard, jump wires, GPIO extension board | Connect everything without soldering | |

Wiring details and Pi setup are in [`pi/README.md`](pi/README.md). [`pi/test_all.py`](pi/test_all.py) checks every connection.

## Tech Stack

- **Device:** Raspberry Pi, Python, gpiozero, Adafruit DHT, smbus2, paho-mqtt
- **Messaging:** MQTT with a Mosquitto broker (a login for each device, topic access list, TLS on AWS)
- **Backend:** FastAPI, fastapi-mqtt, async SQLAlchemy with SQLite, Pydantic, pwdlib (Argon2), PyJWT
- **Frontend:** Jinja templates, Bootstrap 5, Chart.js
- **Hosting:** AWS EC2 with Nginx, a custom domain and HTTPS (Let's Encrypt)

## Project Structure

```
main.py             Web pages, start-up and error handling
routers/            JSON API: user, reading, alert, command
auth.py             Password hashing, login tokens, login cookie
mqtt_client.py      The website's MQTT link to the Pi
sensor_limits.py    Healthy ranges and alerts
models.py           Database tables
schemas.py          Request, response and MQTT message checks
config.py           Settings read from .env
database.py         Async database connection
seed.py             Adds fake readings for testing
fake_pi.py          Pretends to be the Pi, to test MQTT without hardware
templates/          HTML pages
static/             CSS, JavaScript and the logo
mosquitto/          Broker config and access list
pi/                 Code that runs on the Raspberry Pi
```

## Running It Locally

1. Install the requirements and make the settings file:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   ```
   Put a secret key in `.env`. Make one with `python -c "import secrets; print(secrets.token_hex(32))"`.
2. Make the two MQTT users (the passwords file is not committed):
   ```
   mosquitto_passwd -c mosquitto/passwords website
   mosquitto_passwd mosquitto/passwords plant_pi
   ```
   Put the `website` password in `.env` as `MQTT_PASSWORD`.
3. Start the broker, then the website, in two terminals:
   ```
   mosquitto -c mosquitto/mosquitto.conf -v
   uvicorn main:app --reload
   ```
4. Open http://127.0.0.1:8000 and register. (On the laptop, keep `COOKIE_SECURE=false`, because it has no HTTPS.)
5. Start the Pi with `python3 plant_pi.py` (see [`pi/README.md`](pi/README.md)), or test without it using `python fake_pi.py <plant_pi password>`.

Optional: `python seed.py` adds 30 fake readings of each sensor.

## Deployment on AWS

The live site is **https://plantmonitor.garden**.

- **Server:** an AWS EC2 `t3.micro` running Ubuntu 24.04, with an Elastic IP (`16.170.123.236`) and an encrypted 20 GB disk.
- **Firewall (security group):** only SSH (22, from one home IP address), HTTP (80), HTTPS (443) and MQTT over TLS (8883) are open.
- **Domain:** `plantmonitor.garden`, bought on Porkbun. Two DNS `A` records (`@` and `www`) point at the Elastic IP.
- **Docker Compose** ([`docker-compose.yml`](docker-compose.yml)) runs two containers:
  - `fastapi_app`, the website, built from the [`Dockerfile`](Dockerfile). Only Nginx on the server can reach it (port 8000 on `127.0.0.1`).
  - `mosquitto`, the broker, with [`mosquitto/mosquitto-aws.conf`](mosquitto/mosquitto-aws.conf). The website connects inside Docker on 1883, which is not open to the internet. The Pi connects on 8883 with TLS.
- **Nginx** ([`nginx/plant-monitor.conf`](nginx/plant-monitor.conf)) passes requests to the website. **Certbot** got a free Let's Encrypt certificate, turned on HTTPS and sends `http://` visitors to `https://`.
- Mosquitto uses the same certificate. A Certbot hook copies it to `mosquitto/secrets/` and restarts Mosquitto after every renewal.
- **Secrets on the server:** `.env` (a new `SECRET_KEY`, `COOKIE_SECURE=true` and the website's MQTT password) and `mosquitto/secrets/` (MQTT password file and certificate). Neither is in git, and only their owners can read them.

To update the server after pushing new code:
```
cd ~/Plant-monitor
git pull
sudo docker compose up -d --build
```

## Known Issues

- If the Pi loses its connection to the broker, readings taken while it is offline are not saved. The Pi does not keep them to send later.
- The DHT11 sometimes fails a reading. That temperature and humidity are skipped, and the next reading 10 seconds later is used.
- The dashboard does not update by itself. Refresh the page to see new readings.
- Whether the Pi is online is kept in memory, so after the website restarts it shows "Waiting to hear from the Raspberry Pi" until the Pi's next message.
- The healthy ranges are the same for every plant and can only be changed in the code.

## Roadmap

1.  Get the DHT11 and the photoresistor working on the Raspberry Pi
2.  Add the LEDs and the buzzer
3.  Build the FastAPI website with a database, login and alerts
4.  Send readings and commands with MQTT, secured with logins and an access list
5.  Move everything to AWS with a custom domain, HTTPS and MQTT over TLS
6.  Record the screencast, and complete the AI log and cover sheets
