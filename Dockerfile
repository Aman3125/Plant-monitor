FROM python:3.14-slim

WORKDIR /app

# Install the dependencies first, so Docker can reuse this step when only the code changes
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy the website code (.dockerignore keeps out .env, the database and the Pi code)
COPY . .

# --proxy-headers: Nginx passes on that the browser used HTTPS, so links in the pages use https://
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
