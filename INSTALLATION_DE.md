# Installation

Diese Anleitung richtet sich an Personen, die das Hackathon-Projekt lokal auf Windows starten möchten. Das Projekt ist ein Prototyp und braucht keine externen APIs.

## Voraussetzungen

- Python 3.11 oder neuer
- Git
- PowerShell

Optional:

- Docker Desktop, falls du Docker Compose verwenden möchtest

## Repository vorbereiten

```powershell
git clone https://github.com/BotondCsereklye/internet-ein-aus.git
cd internet-ein-aus
```

Falls du bereits im Repository bist:

```powershell
cd internet-ein-aus
```

## Python-Umgebung erstellen

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Falls PowerShell das Aktivieren blockiert:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

## Lokale Konfiguration

```powershell
Copy-Item .env.example .env
```

Öffne `.env` und ersetze mindestens diese Platzhalter:

```dotenv
SECRET_KEY=replace-with-a-long-random-local-secret
BOOTSTRAP_ADMIN_PASSWORD=replace-this-admin-password-123
```

Für eine lokale Demo reicht ein selbst gewählter langer Wert. Committe `.env` nicht.

## Datenbank vorbereiten

```powershell
alembic upgrade head
python scripts\init_db.py --with-demo-data
```

## App starten

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Danach im Browser öffnen:

```text
http://127.0.0.1:8000
```

## Demo-Logins

Admin:

```text
Benutzername: admin
Passwort: Wert aus BOOTSTRAP_ADMIN_PASSWORD in .env
```

Demo-Lehrperson:

```text
Benutzername: teacher.demo
Passwort: TeacherDemo123!
```

## Tests

```powershell
python -m pytest
ruff check .
```

Der komplette Format-Check kann im Altbestand noch Formatunterschiede melden:

```powershell
ruff format --check .
```

## Docker Compose

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Auch hier müssen die Platzhalter in `.env` vorher ersetzt werden.
