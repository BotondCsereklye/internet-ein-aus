# Classroom Internet Control MVP

## 1. Kurze Zusammenfassung der gewaehlten Architektur

Das MVP besteht aus einer zentralen FastAPI-Anwendung mit serverseitig gerenderten Jinja2-Templates, SQLAlchemy-Datenmodell, Session-basierter Authentifizierung, Audit-Log, Scheduler und einer austauschbaren Linux-Integrationsschicht. Fuer die Linux-Seite gibt es zwei Backends:

- `dry-run`: schreibt den gewuenschten Netzwerkzustand in `var/firewall-state.json`
- `nftables`: generiert idempotent eine verwaltete Tabelle `inet classroomctl` und kann sie optional direkt anwenden

Der Scheduler laeuft im selben Prozess und setzt Zeitplanregeln automatisch um. Manueller Eingriff gilt bis zur naechsten geplanten Umschaltung, danach uebernimmt wieder der Zeitplan.

## 2. Annahmen und Trade-offs

- Das MVP unterstuetzt bewusst **Hostnames/FQDNs**, keine pfadbasierten HTTPS-URLs.
- Eine Eingabe wie `https://example.org/path` wird auf `example.org` normalisiert; der Pfad wird dokumentiert, aber nicht technisch erzwungen.
- Die Netzwerkfreigabe fuer Whitelist-Ziele erfolgt ueber DNS-Aufloesung von Hostnames auf IPv4-Adressen und danach ueber nftables-Regeln.
- Classroom-Subnetze werden im MVP als IPv4-CIDR modelliert.
- Zeitplaene sind wiederkehrende Wochenregeln ohne Uebernacht-Slots; Ueberschneidungen werden abgelehnt.
- Ausserhalb expliziter Zeitplanfenster gilt ein globaler Standardzustand, standardmaessig `INTERNET_ON`.
- Fuer ein produktionsreifes URL-Whitelisting mit tieferer Granularitaet waere spaeter ein expliziter HTTP(S)-Proxy oder eine kombinierte DNS-/SNI-Loesung sinnvoll.

Warum diese Entscheidung?

- HTTPS verhindert praktikables Pfad-Whitelisting auf reiner Firewall-Ebene.
- DNS-gestuetztes Host-Allowlisting ist fuer ein schulisches MVP robust genug und auf Debian ohne Spezialinfrastruktur betreibbar.
- Ein zentraler TLS-Proxy waere fuer das MVP deutlich komplexer, organisatorisch anspruchsvoller und datenschutzrelevanter.

## 3. Projektstruktur

```text
.
├── app
│   ├── infrastructure
│   │   └── firewall.py
│   ├── routers
│   │   ├── api.py
│   │   ├── auth.py
│   │   └── ui.py
│   ├── services
│   │   ├── audit.py
│   │   ├── bootstrap.py
│   │   ├── operations.py
│   │   ├── policy.py
│   │   ├── schedule_logic.py
│   │   ├── scheduler.py
│   │   └── settings.py
│   ├── static
│   │   └── styles.css
│   ├── templates
│   │   ├── *.html
│   ├── auth.py
│   ├── config.py
│   ├── database.py
│   ├── dependencies.py
│   ├── enums.py
│   ├── main.py
│   ├── models.py
│   └── schemas.py
├── deploy
│   ├── nftables
│   ├── nginx
│   └── systemd
├── scripts
│   └── init_db.py
├── tests
│   ├── conftest.py
│   ├── test_api_and_scheduler.py
│   └── test_web_flow.py
├── .env.example
├── docker-compose.yml
├── Dockerfile
└── pyproject.toml
```

## 4. Vollstaendiger Code

Der komplette lauffaehige MVP-Code liegt in diesem Repository. Kernpunkte:

- Backend: FastAPI, SQLAlchemy, Argon2-Passworthashes, APScheduler
- Frontend: Jinja2-Templates, funktionale Web-GUI
- Netzwerk: abstrakte Firewall-Adapter-Schicht mit `dry-run` und `nftables`
- Persistenz: SQLite fuer den MVP, ueber `DATABASE_URL` spaeter auf PostgreSQL umstellbar
- Audit: alle relevanten Aenderungen werden in `audit_logs` abgelegt

### Komponentenuebersicht

- `app/main.py`: App-Factory, Startup, Scheduler, Middleware, Routing
- `app/models.py`: Datenmodell
- `app/services/operations.py`: Fachlogik fuer Benutzer, Schulzimmer, Whitelists, Templates, Zeitplaene
- `app/services/scheduler.py`: periodische Anwendung von Zeitplanregeln und Firewall-Sync
- `app/infrastructure/firewall.py`: Linux-Integrationsschicht

### Datenmodell / Entity-Uebersicht

- `User`: Admin oder Lehrperson, inkl. Passwort-Hash und Berechtigungen
- `Classroom`: Raumname, Beschreibung, Subnetz, VLAN, aktueller Zustand, Override-Metadaten
- `ClassroomWhitelistEntry`: direkte Host-Freigabe pro Raum
- `WhitelistTemplate`: wiederverwendbare Hostliste
- `WhitelistTemplateEntry`: Eintraege pro Template
- `ScheduleRule`: Wochenregel mit Wochentag, Start, Ende und Zielzustand
- `AuditLog`: wer, was, wann, welches Objekt, welches Schulzimmer
- `GlobalSetting`: zentrale Settings aus der GUI

## 5. Konfigurationsbeispiele

### Beispiel `.env`

```dotenv
SECRET_KEY=please-change-this
DATABASE_URL=sqlite:///./data/classroomctl.db
BOOTSTRAP_ADMIN_USERNAME=admin
BOOTSTRAP_ADMIN_PASSWORD=ChangeMe123!
TIMEZONE=Europe/Zurich
FIREWALL_BACKEND=dry-run
FIREWALL_APPLY_ENABLED=false
INTERNAL_ALLOWED_CIDRS=10.0.0.0/8,172.16.0.0/12,192.168.0.0/16
SCHEDULE_DEFAULT_STATE=INTERNET_ON
```

### Beispiel fuer produktionsnahen Host-Betrieb mit nftables

```dotenv
FIREWALL_BACKEND=nftables
FIREWALL_APPLY_ENABLED=true
FIREWALL_STATE_FILE=/opt/classroomctl/var/classroomctl.nft
NFT_BINARY=/usr/sbin/nft
SESSION_HTTPS_ONLY=true
```

### URL-Whitelisting technisch umgesetzt

- Eingaben werden als URL oder Host akzeptiert.
- Normalisiert und gespeichert wird nur der Hostname, z. B. `moodle.school.ch`.
- Bei Policy-Anwendung loest das System die Hostnames auf IPv4-Adressen auf.
- Diese Adressen landen in verwalteten nftables-Sets pro Schulzimmer.
- Wenn ein Raum `INTERNET_OFF` ist, werden nur interne CIDRs plus die aufgeloesten Whitelist-IP-Adressen akzeptiert.

### Linux-Regeln technisch umgesetzt

Das `nftables`-Backend schreibt eine komplette, idempotente Managed-Tabelle:

```nft
flush table inet classroomctl
table inet classroomctl {
  set classroom_1_allow_v4 {
    type ipv4_addr
    elements = { 127.0.0.1 }
  }

  chain classroom_forward {
    type filter hook forward priority filter; policy accept;
    ip saddr 192.168.50.0/24 ip daddr { 10.0.0.0/8, 192.168.0.0/16 } accept
    ip saddr 192.168.50.0/24 ip daddr @classroom_1_allow_v4 accept
    ip saddr 192.168.50.0/24 drop
  }
}
```

Wichtig:

- Das MVP verwaltet nur die eigene Tabelle `inet classroomctl`.
- Andere Firewall-Tabellen bleiben getrennt.
- Durch das komplette Neuschreiben der Managed-Tabelle ist die Anwendung idempotent.

## 6. Tests

### Testabdeckung

- UI-Login
- Schalten eines zugewiesenen Schulzimmers durch eine Lehrperson
- Audit-Log-Erstellung bei Statuswechsel
- Anwendung von Templates und direkten Whitelist-Eintraegen
- Dry-run-Firewall-Snapshot
- API-Login und Raumliste
- Scheduler-Logik inklusive manuellem Override

### Tests ausfuehren

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## 7. README mit Installations- und Betriebsanleitung

### Lokaler Start auf Debian oder Ubuntu

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
python scripts/init_db.py --with-demo-data
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Danach ist die Anwendung unter `http://127.0.0.1:8000` erreichbar.

Default-Login nach Initialisierung:

- Admin: `admin / ChangeMe123!`
- Demo-Lehrperson bei `--with-demo-data`: `teacher.demo / TeacherDemo123!`

### Start via Docker Compose

```bash
cp .env.example .env
docker compose up --build
```

Hinweis:

- Das Compose-Setup nutzt standardmaessig `dry-run`.
- Fuer echtes nftables in Containern waeren zusaetzlich `CAP_NET_ADMIN`, Host-Networking und ein sauberes Betriebsmodell notwendig.

### systemd-Deployment

1. Projekt nach `/opt/classroomctl` deployen.
2. Python-Venv in `/opt/classroomctl/.venv` anlegen.
3. `.env` nach `/opt/classroomctl/.env` kopieren und anpassen.
4. Service-Unit aus `deploy/systemd/classroomctl.service` installieren.
5. Optional Nginx mit `deploy/nginx/classroomctl.conf` davor schalten.

### Sicherheitsueberlegungen

- Passwoerter werden mit Argon2 gehasht.
- Session-Cookies sind konfigurierbar und fuer Produktion auf `SESSION_HTTPS_ONLY=true` zu setzen.
- HTML-Formulare sind per CSRF-Token abgesichert.
- Rollenmodell: `ADMIN` und `TEACHER`.
- Lehrpersonen duerfen nur auf zugewiesene Schulzimmer zugreifen.
- Audit-Log protokolliert zentrale Aenderungen nachvollziehbar.
- Privilegierte Netzwerkoperationen sind in einer Backend-Schicht gekapselt.

### Härtung fuer spaetere Produktivversion

- PostgreSQL statt SQLite
- Reverse Proxy mit TLS
- Externer Task-Runner / separater Scheduler-Prozess
- Privileged helper statt direkter `nft`-Ausfuehrung im Webprozess
- Optionaler DNS-Proxy oder expliziter Webproxy fuer feinere Richtlinien
- MFA oder zentrale Schul-SSO-Integration

## 8. Liste offener Punkte / MVP-Grenzen

- HTTPS-Pfad-Whitelisting wird nicht unterstuetzt; nur Hosts/FQDNs.
- DNS-basierte Freigaben koennen bei CDNs und stark wechselnden Ziel-IP-Adressen ungenau sein.
- IPv6 fuer Classroom-Subnetze ist im MVP nicht abgedeckt.
- Der Scheduler laeuft im App-Prozess; fuer HA waere ein separater Worker sinnvoll.
- Datenbankinitialisierung erfolgt per `create_all`; es gibt bewusst noch kein Alembic-Migrationsset.
- Der `nftables`-Pfad setzt ausreichende Host-Rechte und saubere Netzwerktopologie voraus.
