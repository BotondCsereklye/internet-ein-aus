# Installation

This guide explains how to run the hackathon prototype locally on Windows. The project is a prototype and does not require external APIs.

## Requirements

- Python 3.11 or newer
- Git
- PowerShell

Optional:

- Docker Desktop, if you want to use Docker Compose

## Prepare The Repository

```powershell
git clone https://github.com/BotondCsereklye/internet-ein-aus.git
cd internet-ein-aus
```

If you are already inside the repository:

```powershell
cd internet-ein-aus
```

## Create The Python Environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## Local Configuration

```powershell
Copy-Item .env.example .env
```

Open `.env` and replace at least these placeholders:

```dotenv
SECRET_KEY=replace-with-a-long-random-local-secret
BOOTSTRAP_ADMIN_PASSWORD=replace-this-admin-password-123
```

For a local demo, a long value chosen by you is enough. Do not commit `.env`.

## Prepare The Database

```powershell
alembic upgrade head
python scripts\init_db.py --with-demo-data
```

## Start The App

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open this URL in your browser:

```text
http://127.0.0.1:8000
```

## Demo Logins

Admin:

```text
Username: admin
Password: value from BOOTSTRAP_ADMIN_PASSWORD in .env
```

Demo teacher:

```text
Username: teacher.demo
Password: TeacherDemo123!
```

## Tests

```powershell
python -m pytest
ruff check .
```

The full format check may still report formatting differences in older files:

```powershell
ruff format --check .
```

## Docker Compose

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Replace the placeholders in `.env` before starting.
