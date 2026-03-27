# Squid-Webfilter für URL-/Pfad-Whitelisting

Die Anwendung generiert bei `WEBFILTER_BACKEND=squid` eine verwaltete Squid-Konfiguration in `SQUID_CONFIG_FILE`. Damit können Host- und URL-/Pfad-Präfix-Regeln technisch erzwungen werden.

## Debian-Pakete

```bash
sudo apt update
sudo apt install squid-openssl
```

## TLS-Interception vorbereiten

Für HTTPS-Pfadregeln muss Squid TLS-Verbindungen aufbrechen können. Dafür braucht es:

1. eine lokale Schul-/Projekt-CA
2. ein Server-Zertifikat und den privaten Schlüssel an den in `.env` gesetzten Pfaden
3. Vertrauen dieser CA auf den Windows-Clients im Schulzimmer

Beispielwerte aus `.env.example`:

- `SQUID_TLS_CERT_PATH=/etc/squid/classroomctl-proxy.pem`
- `SQUID_TLS_KEY_PATH=/etc/squid/classroomctl-proxy.key`
- `SQUID_TLS_DB_PATH=/var/lib/ssl_db`

Die Zertifikatsdatenbank wird einmalig initialisiert:

```bash
sudo /usr/lib/squid/security_file_certgen -c -s /var/lib/ssl_db -M 16MB
sudo chown -R proxy:proxy /var/lib/ssl_db
```

## App-Konfiguration

Für produktive URL-Durchsetzung sind typischerweise diese Werte nötig:

```dotenv
FIREWALL_BACKEND=nftables
FIREWALL_APPLY_ENABLED=true
WEBFILTER_BACKEND=squid
SQUID_CONFIG_FILE=/opt/classroomctl/var/classroomctl-squid.conf
SQUID_HTTP_PORT=3129
SQUID_HTTPS_PORT=3130
SESSION_HTTPS_ONLY=true
```

## Verkehrsführung

- Der Linux-Server muss Gateway oder transparenter Umleitungs-Punkt für die Schulzimmernetze sein.
- Das nftables-Backend leitet bei `INTERNET_OFF` HTTP und HTTPS auf die lokalen Squid-Ports um.
- Interne Netze aus `INTERNAL_ALLOWED_CIDRS` bleiben direkt erreichbar.

## Betrieb

Die App schreibt die Squid-Konfiguration bei jeder Policy-Änderung neu. Nutze entweder:

- den System-Squid-Dienst mit `-f /opt/classroomctl/var/classroomctl-squid.conf`, oder
- die mitgelieferte Beispiel-Unit `deploy/systemd/classroomctl-squid.service`

Wichtig:

- Ohne auf den Clients vertraute CA kann Squid HTTPS-Pfade nicht sauber filtern.
- Reine Hostfreigaben funktionieren ebenfalls über Squid und bleiben damit konsistent mit URL-Regeln.
