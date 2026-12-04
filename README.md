# Manuskript-Tracker

Kleines, responsives Dashboard zum Verwalten von Roman-Einreichungen. Die Daten liegen in SQLite unter `./data` und überleben Container-Updates.

## Start

```bash
cp .env.example .env
# AUTH_USER und AUTH_PASSWORD in .env anpassen
docker compose up -d --build
```

Danach ist die Anwendung unter `http://localhost:8080` erreichbar. Benutzername und Passwort werden ausschließlich aus `.env` gelesen.

Für den produktiven Betrieb ein starkes Passwort in `.env` setzen und den Port 8080 im Reverse-Proxy auf diese Anwendung weiterleiten. HTTPS und Subdomains bleiben dabei Aufgabe des Reverse-Proxys. `.env` gehört nicht ins Repository.

## Enthalten

- mehrere Bücher und mehrere Autorennamen; Einreichungen gehören jeweils zu einem Buch
- Unterscheidung Verlag / Agentur
- Status Entwurf, Abgesendet, Rückmeldung erhalten, Abgelehnt
- Absendungs- und Rückmeldedatum, Notizen
- vollständiger Änderungsverlauf pro Einreichung
- Suche, Filter und Kennzahlen
- SQLite-Persistenz via `./data:/app/data`
