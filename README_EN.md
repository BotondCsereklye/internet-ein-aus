# Internet ein und aus

[Deutsch](./README.md) | **English** | [Installation EN](./INSTALLATION_EN.md) | [User Guide EN](./USER_GUIDE_EN.md)

A hackathon prototype from a BBB Hackathon challenge in March 2026. The project demonstrates a central web interface for switching internet access on or off per classroom or subnet. After the hackathon, the repository was cleaned up technically, documented and made reproducible for local testing.

The internal package name is still `classroom-internet-control`.

## What problem does it solve?

Schools may need controlled internet access for specific rooms, subnets or time windows. This prototype shows how a central web UI could manage rules, schedules, roles and audit entries without directly changing production network infrastructure. The dry-run mode makes the idea locally testable.

## What does it help with?

- Model classrooms and subnets centrally
- Manage internet status and schedules as rules
- Demonstrate admin and teacher roles
- Store changes in an audit log
- Export firewall and web filter state as dry-run data
- Explain a hackathon concept clearly for recruiters

## Documentation

- Installation: [Deutsch](./INSTALLATION_DE.md) | [English](./INSTALLATION_EN.md)
- User guide: [Deutsch](./BENUTZERANLEITUNG_DE.md) | [English](./USER_GUIDE_EN.md)

## Status

- Hackathon prototype
- cleaned up and documented after the event
- locally testable
- not production-ready
- deployment files are examples for Linux-like tests, not a final operations approval

## Features

- Set internet status per classroom/subnet
- Role model with `ADMIN` and `TEACHER`
- Login through web form and API
- CSRF protection for HTML forms
- Allow rules for hosts and URL prefixes
- Reusable allow-list templates
- Schedules and manual overrides
- Audit log for central changes
- Dry-run output for firewall and web filter state
- Optional example files for nginx, systemd, nftables and Squid

## Tech Stack

- Python 3.11+
- FastAPI
- Jinja2 templates
- SQLAlchemy
- Alembic
- APScheduler
- pytest
- Docker / Docker Compose optional

## Screenshot

![Hackathon demo](docs/assets/hackathon-demo.png)

## Demo GIF

![Short tutorial GIF](docs/assets/tutorial-demo.gif)

## Installation

For local development, Python 3.11 or newer is required.

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

macOS/Linux:

```bash
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp -n .env.example .env
```

Adjust at least these placeholders in `.env`:

```dotenv
SECRET_KEY=replace-with-a-long-random-local-secret
BOOTSTRAP_ADMIN_PASSWORD=replace-this-admin-password-123
```

## Usage

Create database tables:

```bash
alembic upgrade head
```

Optionally load demo data:

```bash
python scripts/init_db.py --with-demo-data
```

Start the app:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open:

```text
http://127.0.0.1:8000
```

The admin login is read from `.env`:

- Username: value from `BOOTSTRAP_ADMIN_USERNAME`, default `admin`
- Password: value from `BOOTSTRAP_ADMIN_PASSWORD`

With `--with-demo-data`, a demo login is created:

- Username: `teacher.demo`
- Password: `TeacherDemo123!`

## Tests

```bash
python -m pytest
```

The tests use temporary SQLite files and do not need external APIs.

## Repository Metadata Suggestion

- Description: `Hackathon prototype for centrally scheduling and controlling classroom internet access with FastAPI.`
- Topics: `python`, `fastapi`, `hackathon`, `classroom-management`, `network-control`, `access-control`, `sqlite`, `school-project`

## Docker

Optional Docker Compose start:

Windows PowerShell:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

macOS/Linux:

```bash
cp -n .env.example .env
docker compose up --build
```

Adjust the placeholders in `.env` before starting.
