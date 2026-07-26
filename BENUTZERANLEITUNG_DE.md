# Benutzeranleitung

Diese Anleitung erklärt die Bedienung des Prototyps ohne tiefes Vorwissen. Die Anwendung ist als Hackathon-Demo gedacht und nicht als fertiges Produkt für einen echten Schulbetrieb.

## Ziel Der Anwendung

Die App zeigt, wie Internetzugang pro Schulzimmer gesteuert werden könnte. Ein Raum hat ein Subnetz, einen aktuellen Internetstatus und optional Freigaben für bestimmte Websites.

## Anmelden

Starte die App lokal und öffne:

```text
http://127.0.0.1:8000
```

Für die Demo kannst du dich als Lehrperson anmelden:

```text
Benutzername: teacher.demo
Passwort: TeacherDemo123!
```

Der Admin-Login nutzt das Passwort aus deiner lokalen `.env`.

## Dashboard

Nach dem Login zeigt das Dashboard die sichtbaren Schulzimmer.

Pro Schulzimmer siehst du:

- Name des Raums
- Subnetz und VLAN
- aktuellen Internetstatus
- Quelle der letzten Änderung
- Schaltflächen für `Internet ein`, `Internet aus` und `Details`

## Internet Ein- Und Ausschalten

Auf dem Dashboard oder in der Detailansicht kannst du den Status eines Raums ändern.

- `Internet ein` setzt den Raum auf freigegeben.
- `Internet aus` sperrt den Raum gemäss Prototyp-Policy.

Im Dry-run wird dabei keine echte Firewall verändert. Die App schreibt nur den gewünschten Zustand in lokale Dateien unter `var/`.

## Detailansicht

Über `Details` öffnest du einen einzelnen Raum.

Dort kannst du nachvollziehen:

- aktueller Status
- manuelle Steuerung
- Freigaben
- zugewiesene Templates
- Zeitplanregeln
- Raumdaten und Lehrpersonen-Zuweisung

## Freigaben

Eine Freigabe erlaubt bestimmte Ziele, auch wenn der Raum auf `Internet aus` steht.

Es gibt zwei Arten:

- Host, zum Beispiel `example.org`
- URL-Präfix, zum Beispiel `https://example.org/course/1`

Wichtig: HTTPS-Pfadregeln sind technisch anspruchsvoll. Für echte Pfadkontrolle bräuchte es einen Webfilter mit TLS-Interception. Das ist im Prototyp dokumentiert, aber nicht als fertige Betriebsfreigabe zu verstehen.

## Templates

Templates sind wiederverwendbare Freigabe-Sammlungen. Ein Admin kann ein Template an mehrere Räume hängen, statt dieselben Websites mehrfach einzutragen.

## Zeitpläne

Zeitpläne definieren automatische Regeln pro Wochentag und Uhrzeit. Beispiel:

```text
Montag, 08:00 bis 09:45: Internet aus
```

Wenn keine passende Regel aktiv ist, gilt der globale Standardzustand.

## Audit

Im Audit-Bereich werden wichtige Änderungen angezeigt. Das hilft beim Nachvollziehen, wer wann etwas geändert hat.

## Konto

Unter `Mein Konto` kannst du dein eigenes Passwort ändern und dich danach sauber abmelden.

## Grenzen

- Der Prototyp ist für Lernen und Demonstration gedacht.
- Dry-run verändert keine echte Netzwerkinfrastruktur.
- Die Linux-Dateien unter `deploy/` sind Beispiele und müssen vor echtem Einsatz geprüft werden.
- Rechtliche und organisatorische Fragen zu Webfilterung sind nicht geklärt.
