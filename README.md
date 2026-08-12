# Internet ein und aus

**Deutsch** | [English](./README_EN.md) | [Installation EN](./INSTALLATION_EN.md) | [User Guide EN](./USER_GUIDE_EN.md)

Ein Hackathon-Prototyp aus einer BBB-Hackathon-Challenge im März 2026. Das Projekt zeigt eine zentrale Weboberfläche, mit der der Internetzugang pro Schulzimmer oder Subnetz ein- und ausgeschaltet werden kann. Nach dem Hackathon wurde das Repository technisch aufgeräumt, dokumentiert und lokal nachvollziehbar gemacht.

Der interne Paketname lautet weiterhin `classroom-internet-control`.

## Welches Problem löst das Projekt?

In Schulen kann es Situationen geben, in denen Internetzugang gezielt für einzelne Zimmer, Subnetze oder Zeitfenster gesteuert werden soll. Dieser Prototyp zeigt, wie eine zentrale Weboberfläche Regeln, Zeitpläne, Rollen und Audit-Einträge verwalten könnte, ohne direkt produktive Netzwerkinfrastruktur zu verändern. Der Dry-run-Modus macht die Idee lokal testbar.

## Wobei hilft es?

- Unterrichtsräume und Subnetze zentral modellieren
- Internetstatus und Zeitpläne als Regeln verwalten
- Admin- und Teacher-Rollen demonstrieren
- Änderungen nachvollziehbar im Audit-Log speichern
- Firewall- und Webfilter-Zustände als Dry-run ausgeben
- ein Hackathon-Konzept für Recruiter technisch verständlich dokumentieren

## Dokumentation

- Installation: [Deutsch](./INSTALLATION_DE.md) | [English](./INSTALLATION_EN.md)
- Benutzeranleitung: [Deutsch](./BENUTZERANLEITUNG_DE.md) | [English](./USER_GUIDE_EN.md)

## Status

- Hackathon-Prototyp
- nachträglich bereinigt und dokumentiert
- lokal testbar
- nicht production-ready
- Deploy-Dateien sind Beispiele für Linux-nahe Tests, keine fertige Betriebsfreigabe

## Background

Die Idee entstand im Kontext einer BBB-Hackathon-Challenge im März 2026. Der Prototyp sollte zeigen, wie Lehrpersonen oder Admins den Internetzugang für einzelne Schulzimmer kontrollieren und zeitlich planen könnten.

Die Anwendung ist bewusst klein gehalten: Sie speichert Räume, Logins, Freigabe-Regeln, Templates, Zeitpläne und Audit-Einträge. Daraus erzeugt sie im Dry-run JSON-Snapshots und optional Linux-Konfigurationsdateien für nftables und Squid.

## Features

- Internetstatus pro Schulzimmer/Subnetz setzen
- Rollenmodell mit `ADMIN` und `TEACHER`
- Login über Webformular und API
- CSRF-Schutz für HTML-Formulare
- Freigabe-Regeln für Hosts und URL-Präfixe
- wiederverwendbare Freigabe-Templates
- Zeitpläne und manuelle Overrides
- Audit-Log für zentrale Änderungen
- Dry-run-Ausgabe für Firewall- und Webfilter-Status
- optionale Beispiel-Dateien für nginx, systemd, nftables und Squid

## Tech Stack

- Python 3.11+
- FastAPI
- Jinja2 Templates
- SQLAlchemy
- Alembic
- APScheduler
- pytest
- Docker / Docker Compose optional

## Screenshot

![Hackathon-Demo](docs/assets/hackathon-demo.png)

## Demo-GIF

![Kurzes Tutorial-GIF](docs/assets/tutorial-demo.gif)

## Installation

Für die lokale Entwicklung wird Python 3.11 oder neuer benötigt.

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

Passe in `.env` mindestens diese Platzhalter an:

```dotenv
SECRET_KEY=replace-with-a-long-random-local-secret
BOOTSTRAP_ADMIN_PASSWORD=replace-this-admin-password-123
```

## Usage

Datenbanktabellen erstellen:

```bash
alembic upgrade head
```

Optional Demo-Daten anlegen:

```bash
python scripts/init_db.py --with-demo-data
```

App starten:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Danach ist die Anwendung unter `http://127.0.0.1:8000` erreichbar.

Der Admin-Login wird aus `.env` gelesen:

- Benutzername: Wert aus `BOOTSTRAP_ADMIN_USERNAME`, standardmässig `admin`
- Passwort: Wert aus `BOOTSTRAP_ADMIN_PASSWORD`

Mit `--with-demo-data` wird zusätzlich ein Demo-Login angelegt:

- Benutzername: `teacher.demo`
- Passwort: `TeacherDemo123!`

Healthcheck:

```bash
curl http://127.0.0.1:8000/healthz
```

## Tests

```bash
python -m pytest
```

Die Tests nutzen SQLite-Dateien in temporären Verzeichnissen und brauchen keine externen APIs.

## Repository-Metadaten Vorschlag

- Description: `Hackathon prototype for centrally scheduling and controlling classroom internet access with FastAPI.`
- Topics: `python`, `fastapi`, `hackathon`, `classroom-management`, `network-control`, `access-control`, `sqlite`, `school-project`

## Docker

Optional kann die App auch per Docker Compose gestartet werden:

Windows PowerShell:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Unter macOS/Linux:

```bash
cp -n .env.example .env
docker compose up --build
```

Vor dem Start müssen die Platzhalter in `.env` angepasst werden.

## Project Structure

```text
.
├── alembic/                 # Datenbankmigrationen
├── app/                     # FastAPI-App, Templates, Services und Infrastruktur-Adapter
│   ├── infrastructure/      # Dry-run-, nftables- und Squid-Ausgabe
│   ├── routers/             # API- und UI-Routen
│   ├── services/            # Fachlogik, Scheduler, Policy-Aufbereitung
│   ├── static/              # CSS
│   └── templates/           # Jinja2-HTML
├── deploy/                  # Beispielkonfigurationen für Linux-nahe Tests
├── docs/assets/             # Screenshot und Demo-GIF für README und Portfolio
├── scripts/                 # Hilfsskripte für lokale Initialisierung
├── tests/                   # pytest-Testfälle
├── .env.example             # Beispielkonfiguration ohne echte Secrets
├── Dockerfile
└── pyproject.toml
```

## Configuration Notes

Standardmässig läuft die App im Dry-run:

- `FIREWALL_BACKEND=dry-run` schreibt den gewünschten Firewall-Zustand nach `var/firewall-state.json`
- `WEBFILTER_BACKEND=dry-run` schreibt die gewünschten Webfilter-Regeln nach `var/webfilter-state.json`

Die Modi `nftables` und `squid` erzeugen Linux-nahe Konfigurationen. Sie wurden für den Prototyp vorbereitet, müssen aber vor einem echten Einsatz durch eine verantwortliche Fachperson geprüft werden.

Für URL-/Pfad-Regeln über HTTPS reicht eine normale Firewall nicht aus. Dafür wäre ein Webfilter mit TLS-Interception und einer auf den Clients vertrauten CA nötig. Das ist ein wichtiger technischer und organisatorischer Grenzpunkt dieses Prototyps.

## Limitations

- Hackathon-Prototyp, nicht production-ready
- keine ausgereifte Benutzerverwaltung für einen echten Schulbetrieb
- keine zentrale Session- oder Rate-Limit-Speicherung über mehrere Prozesse hinweg
- DNS-Auflösung und Policy-Ausgabe sind nur so zuverlässig wie die lokale Umgebung
- Linux-/Squid-/nftables-Dateien sind nachvollziehbare Beispiele, keine geprüfte Betriebsanleitung
- rechtliche und organisatorische Fragen rund um Webfilterung und TLS-Interception sind nicht geklärt

## License

Aktuell enthält das Repository keine Lizenzdatei. Da die Git-Historie mehrere Mitwirkende zeigt, sollte die Lizenzentscheidung vor einer öffentlichen Freigabe mit den Mitwirkenden geklärt werden.
