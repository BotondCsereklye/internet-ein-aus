# Classroom Internet Control

Zentrale Webanwendung zur Steuerung des Internetzugangs pro Schulzimmer/Subnetz mit Benutzer-Logins, Audit-Log, Templates, Zeitplänen und Linux-Policy-Ausgabe.

## Architektur

Die Anwendung besteht aus vier Schichten:

- FastAPI + serverseitige Jinja2-Templates für die Web-GUI
- SQLAlchemy + Alembic für Persistenz und Migrationen
- Scheduler für Zeitpläne und DNS-/Policy-Refresh
- Linux-Integrationsschicht für Firewall und Webfilter

### Linux-Integrationspfade

- `FIREWALL_BACKEND=dry-run`: schreibt den gewünschten Firewall-Zustand nach `var/firewall-state.json`
- `FIREWALL_BACKEND=nftables`: erzeugt eine verwaltete `inet classroomctl`-Tabelle
- `WEBFILTER_BACKEND=dry-run`: schreibt die gewünschten Webfilter-Regeln nach `var/webfilter-state.json`
- `WEBFILTER_BACKEND=squid`: erzeugt eine verwaltete Squid-Konfiguration für Host- und URL-/Pfad-Regeln

## Fachlich umgesetzte Anforderungen

- Internet pro Schulzimmer/Subnetz ein- und ausschalten
- individuelle Logins pro Lehrperson
- Rollenmodell mit `ADMIN` und `TEACHER`
- wiederverwendbare Freigabe-Templates
- Zeitpläne für automatische Sperrung
- Audit-Log für zentrale Änderungen
- Passwortänderung für eingeloggte Benutzer
- produktionsnahe Deploy-Bausteine für Debian/Linux

## Host- und URL-Freigaben

Die Anwendung unterstützt zwei Regeltypen:

- `HOST`: gibt eine ganze Website bzw. einen gesamten Host frei, z. B. `moodle.schule.ch`
- `URL_PREFIX`: gibt ein vollständiges URL-/Pfad-Präfix frei, z. B. `https://moodle.schule.ch/kurs/123`

### Wichtiger technischer Unterschied

- Hostregeln können sowohl im Dry-run als auch in der produktiven Linux-Architektur sauber verarbeitet werden.
- URL-/Pfad-Regeln werden technisch über den Webfilter erzwungen.
- Für **HTTPS-Pfad-Whitelisting** ist `WEBFILTER_BACKEND=squid` plus TLS-Interception mit vertrauter Schul-CA auf den Clients erforderlich.

Ohne Squid/TLS-Interception kann eine Firewall zwar Zielhosts/IPs steuern, aber keine einzelnen HTTPS-Unterseiten unterscheiden.

## Projektstruktur

```text
.
├── alembic
├── app
│   ├── infrastructure
│   │   ├── firewall.py
│   │   └── webfilter.py
│   ├── routers
│   ├── services
│   ├── static
│   ├── templates
│   ├── auth.py
│   ├── config.py
│   ├── database.py
│   ├── dependencies.py
│   ├── enums.py
│   ├── main.py
│   ├── models.py
│   ├── schemas.py
│   └── ui_labels.py
├── deploy
│   ├── nftables
│   ├── nginx
│   ├── squid
│   └── systemd
├── scripts
├── tests
├── .env.example
├── Dockerfile
└── pyproject.toml
```

## Konfiguration

`.env.example` enthält alle relevanten Schalter. Wichtige Gruppen:

### App / Datenbank

```dotenv
SECRET_KEY=please-change-this
DATABASE_URL=sqlite:///./data/classroomctl.db
TIMEZONE=Europe/Zurich
```

### Firewall

```dotenv
FIREWALL_BACKEND=dry-run
FIREWALL_APPLY_ENABLED=false
NFT_BINARY=nft
FIREWALL_STATE_FILE=./var/classroomctl.nft
FIREWALL_DRY_RUN_OUTPUT=./var/firewall-state.json
```

### Webfilter

```dotenv
WEBFILTER_BACKEND=dry-run
WEBFILTER_DRY_RUN_OUTPUT=./var/webfilter-state.json
SQUID_CONFIG_FILE=./var/classroomctl-squid.conf
SQUID_HTTP_PORT=3129
SQUID_HTTPS_PORT=3130
SQUID_VISIBLE_HOSTNAME=classroomctl-proxy.local
SQUID_TLS_CERT_PATH=/etc/squid/classroomctl-proxy.pem
SQUID_TLS_KEY_PATH=/etc/squid/classroomctl-proxy.key
SQUID_TLS_DB_PATH=/var/lib/ssl_db
SQUID_DYNAMIC_CERT_MEM_CACHE_MB=16
```

### Produktivbeispiel für vollständige URL-Durchsetzung

```dotenv
FIREWALL_BACKEND=nftables
FIREWALL_APPLY_ENABLED=true
WEBFILTER_BACKEND=squid
FIREWALL_STATE_FILE=/opt/classroomctl/var/classroomctl.nft
SQUID_CONFIG_FILE=/opt/classroomctl/var/classroomctl-squid.conf
SESSION_HTTPS_ONLY=true
```

## Datenbank und Alembic

Die Datenbankstruktur ist versioniert. Vor dem produktiven Start sollte immer Alembic laufen:

```bash
alembic upgrade head
```

Neue Migration erzeugen:

```bash
alembic revision --autogenerate -m "kurze_beschreibung"
```

Wichtig:

- Bestehende Datenbanken aus älteren Ständen müssen vor dem Start auf `head` migriert werden.
- Die aktuelle Migration ergänzt die bisherigen Host-Einträge um strukturierte `HOST`- und `URL_PREFIX`-Regeln.

## Lokaler Start

Empfohlene Debian-Pakete:

```bash
sudo apt update
sudo apt install -y python3 python3-venv build-essential curl
```

Danach:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp -n .env.example .env
alembic upgrade head
python scripts/init_db.py --with-demo-data
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Danach ist die Anwendung unter `http://127.0.0.1:8000` erreichbar.

Standard-Login:

- Admin: `admin / ChangeMe123!`
- Demo-Lehrperson mit `--with-demo-data`: `teacher.demo / TeacherDemo123!`

Healthcheck prüfen:

```bash
curl http://127.0.0.1:8000/healthz
```

## Produktiver Betrieb auf Debian/Linux

### 1. App-Server

- `deploy/systemd/classroomctl.service`
- optional Nginx davor mit `deploy/nginx/classroomctl.conf` oder `deploy/nginx/classroomctl-tls.conf`

### 2. Firewall

- `deploy/nftables/README.md`
- produktiv mit `FIREWALL_BACKEND=nftables`

### 3. Webfilter für URL-/Pfad-Regeln

- `deploy/squid/README.md`
- `deploy/systemd/classroomctl-squid.service`

Für vollständiges HTTPS-Pfad-Whitelisting gilt:

1. Squid mit `WEBFILTER_BACKEND=squid` aktivieren
2. TLS-Zertifikat/Key für Squid bereitstellen
3. Zertifikatsdatenbank initialisieren
4. eigene CA auf den Windows-Clients im Schulzimmer vertrauen
5. Linux-Server als Gateway bzw. transparenter Redirect-Punkt für die Schulzimmernetze betreiben

Das nftables-Backend leitet bei `INTERNET_OFF` Webverkehr der betroffenen Subnetze automatisch auf die lokalen Squid-Ports um. Interne Netze aus `INTERNAL_ALLOWED_CIDRS` bleiben direkt erreichbar.

## Dry-run und Testbarkeit

Auch ohne produktive Linux-Rechte lässt sich die Zielkonfiguration prüfen:

- Firewall-Snapshot: `var/firewall-state.json`
- Webfilter-Snapshot: `var/webfilter-state.json`

Damit können Policy-Änderungen, Templates und Zeitpläne lokal verifiziert werden, bevor nftables oder Squid produktiv aktiviert werden.
Die Verzeichnisse `data/` und `var/` sind bewusst als lokale Laufzeit-Arbeitsverzeichnisse gedacht und per `.gitignore` aus dem Repository ausgeschlossen.

## Tests

Tests ausführen:

```bash
pytest
```

## Docker / Compose

Optional kann die Anwendung auch per Docker gestartet werden:

```bash
cp -n .env.example .env
docker compose up --build
```

Das Image enthält die Alembic-Dateien, sodass Migrationen bei Bedarf auch innerhalb des Containers ausgeführt werden können.

Abgedeckt sind unter anderem:

- Login und Rollen-/Rechteprüfung
- CSRF-Schutz
- Schulzimmer-Schaltung
- Audit-Log
- Zeitpläne und Overrides
- Host- und URL-Regeln
- Dry-run-Snapshots
- Passwortänderung
- Rate-Limiting

## Sicherheitsaspekte

- Argon2-Passworthashes
- Session-basierte Anmeldung
- CSRF-Schutz für HTML-Formulare
- Rollen-/Rechteprüfung pro Raum
- Audit-Log
- Login-Rate-Limit
- Passwortänderung für eingeloggte Benutzer

## Bekannte Betriebsgrenzen

Die Anforderungen sind funktional umgesetzt, aber produktiv hängen einige Punkte von der Umgebung ab:

- HTTPS-Pfadregeln brauchen eine auf den Clients vertraute CA und aktiviertes Squid-SSL-Bumping.
- Die Linux-Maschine muss im Netzpfad der Schulzimmer liegen, damit nftables-Redirects und Webfilter greifen.
- Der In-Memory-Rate-Limiter und DNS-Cache sind pro App-Prozess lokal.
