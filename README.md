<p align="center">
  <a href="https://dennisrapp.com"><img src="docs/agency-logo.png" alt="Dennis Rapp IT-Agency" width="96" height="96"></a>
</p>

# R.U.N. – Rapid URL Navigator

Website-Checker: URL eingeben, in Sekunden ein Bericht zu SEO, Performance, Sicherheit, Content und Datenschutz. Export als PDF oder Markdown.

Ein Projekt der [Dennis Rapp IT-Agency](https://dennisrapp.com). Lizenz: [GNU GPL v3](LICENSE).

- **Backend:** FastAPI (Python 3.11), `httpx`, `BeautifulSoup`
- **Frontend:** React 18, Vite, Tailwind, `@react-pdf/renderer`
- **Deployment:** Docker Compose (Caddy für HTTPS, nginx liefert das Frontend aus und leitet `/api/` an das Backend weiter)

## Was geprüft wird

| Bereich | Gewicht | Prüfungen |
|---|---|---|
| SEO | 30 % | Title, Meta-Description, H1, `robots.txt`, `sitemap.xml`, Canonical, Open Graph, `lang`, Viewport, Alt-Texte, JSON-LD |
| Performance | 30 % | Google PageSpeed (mobil): Scores sowie FCP, LCP, TBT, CLS, Speed Index |
| Sicherheit | 15 % | HTTPS, HTTP→HTTPS-Weiterleitung, SSL-Zertifikat (Gültigkeit, Ablauf), HSTS, X-Frame-Options, X-Content-Type-Options, Referrer-Policy, CSP |
| Content | 10 % | Textmenge, Überschriftenstruktur, Alt-Texte, interne und externe Links |
| Datenschutz | 15 % | Tracker und Werbe-Pixel, Drittanbieter-Einbindungen (Google Fonts, Karten, Videos), Einwilligungslösung (Cookie-Banner, erkannt u. a. Cookiebot, Usercentrics, Borlabs, Complianz, Cockpit Legal), Cookies beim ersten Aufruf, Impressum- und Datenschutz-Link |

Der Datenschutz-Check liest nur das ausgelieferte HTML. Er prüft nicht, ob Dienste vor der Einwilligung tatsächlich blockiert werden, und ersetzt keine Rechtsberatung. Dienste, die laut Consent-Lösung erst nach Zustimmung geladen werden (z. B. `data-service`-Platzhalter), gelten als abgesichert.

Jeder Check ergibt `pass` (2 Punkte), `warning` (1) oder `fail` (0); `info` zählt nicht. Der Bereichsscore ist der Punkteanteil in Prozent, der Gesamtscore die gewichtete Summe. Ist keine Performance-Messung verfügbar, geht dafür 50 in den Gesamtscore ein.

## Lokal entwickeln

Voraussetzungen: Python 3.11+, Node 20+.

```bash
# Backend (Port 8000)
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload

# Frontend (Port 5173, proxyt /api an localhost:8000)
cd frontend
npm install
npm run dev
```

Dann `http://localhost:5173` öffnen. Die API-Doku liegt unter `http://localhost:8000/docs`.

## Tests

Die Backend-Tests laufen komplett offline: HTTP und DNS werden gemockt, es gibt keine echten Netzwerkzugriffe und keinen API-Key.

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

Abgedeckt sind der SSRF-Schutz (inkl. Weiterleitungen), das Rate-Limiting, die vier Analyzer, die Score-Berechnung und die API-Routen mit ihren Fehlerfällen (400/429/502).

## Konfiguration

**Backend** (`backend/.env`, Vorlage: `backend/.env.example`)

| Variable | Bedeutung | Standard |
|---|---|---|
| `PAGESPEED_API_KEY` | Google-PageSpeed-API-Key. Ohne Key sind die Anfragen stark limitiert (schnell HTTP 429). | leer |
| `ALLOWED_ORIGINS` | Kommagetrennte Liste zusätzlicher CORS-Origins, z. B. `https://example.com` | leer |
| `RATE_LIMIT_PER_MINUTE` | Scans pro IP und Minute (`0` = aus) | `5` |
| `RATE_LIMIT_PER_HOUR` | Scans pro IP und Stunde (`0` = aus) | `30` |

**Werbekarte der Dennis Rapp IT-Agency** (Start- und Ergebnisseite): Inhalt in `frontend/public/promo/promo.json` (Überschrift, Text, Pluspunkte, Button). Im Button-Link steht `{url}` für die geprüfte Adresse. Fehlt die Datei, greift ein eingebauter Standardtext. Auf dem VPS ist das Verzeichnis in den Container eingebunden: Datei ändern, committen, auf dem Server `git pull`, fertig, ohne Neubau.

Die Startseite akzeptiert `?url=example.com` und füllt damit das Eingabefeld vor.

## Deployment (mit HTTPS)

Voraussetzungen: ein Server mit Docker, eine Domain, deren DNS-Eintrag auf den Server zeigt, und offene Ports 80 und 443.

```bash
cp backend/.env.example backend/.env    # und ausfüllen
cp .env.example .env                     # DOMAIN (Pflicht) setzen
docker compose -f docker-compose.prod.yml up -d --build
```

`deploy.sh` macht auf dem Server `git pull`, baut neu und räumt alte Images auf.

Aufbau: **Caddy** (Ports 80/443) → **nginx** (Frontend, intern) → **Backend** (intern). Caddy holt und erneuert das Let's-Encrypt-Zertifikat automatisch, leitet HTTP auf HTTPS um und setzt den HSTS-Header. Die Zertifikate liegen im Docker-Volume `caddy_data`; das Volume nicht löschen, sonst gelten die Let's-Encrypt-Limits für Neuausstellungen. Konfiguration: `Caddyfile`.

- Ohne `DOMAIN` bricht `docker compose` mit einer Fehlermeldung ab.
- `docker-compose.yml` ist für die Entwicklung gedacht (HTTP auf Port 80, Backend zusätzlich auf Port 8000, kein HTTPS).
- Das Rate-Limit nutzt die Client-IP. Caddy übergibt sie als `X-Forwarded-For`, nginx übernimmt sie aus dem Docker-Netz (`frontend/nginx.conf`). Steht vor Caddy noch ein weiterer Proxy (z. B. Cloudflare), muss dieser Caddy als vertrauenswürdig eingerichtet werden (`trusted_proxies`), sonst teilen sich alle Nutzer ein Limit.
- Die Rate-Limit-Zähler liegen im Arbeitsspeicher. Das ist für einen einzelnen uvicorn-Prozess (wie im Dockerfile) gedacht; bei mehreren Workern oder Replikas wäre ein gemeinsamer Speicher wie Redis nötig.

### Variante: VPS mit vorhandenem nginx

Belegt ein anderer Webserver schon Port 80/443, nutzt du statt Caddy `docker-compose.vps.yml`:

```bash
docker compose -f docker-compose.vps.yml up -d --build
```

Das Frontend lauscht dann nur auf `172.18.0.1:8080` (Docker-Bridge). Der vorhandene nginx leitet die Domain per `proxy_pass http://172.18.0.1:8080` dorthin, setzt `X-Forwarded-For` auf `$remote_addr` und kümmert sich um das Zertifikat. Backend und Frontend laufen im eigenen Compose-Projekt `run` mit Speichergrenzen.

## Sicherheit

Das Backend ruft die eingegebenen URLs selbst ab. Deshalb gilt:

- **SSRF-Schutz:** Adressen, die auf interne oder reservierte IPs zeigen (Loopback, private Netze, Link-local/Cloud-Metadaten), werden abgelehnt. Das gilt auch für jede Weiterleitung. Erlaubt sind nur `http`/`https`, nur Port 80 und 443, und keine URLs mit Zugangsdaten. Code: `backend/app/safe_url.py`.
- **Rate-Limiting:** pro IP, siehe Konfiguration. Code: `backend/app/rate_limit.py`.
- Bekannte Restlücke: DNS-Rebinding (der Hostname wird zwischen Prüfung und Verbindungsaufbau erneut aufgelöst).

## API

`POST /api/analyze` mit `{"url": "example.com"}` liefert den Gesamtbericht (`overall_score`, `seo`, `performance`, `security`, `content`, `http_status`, …).

| Status | Bedeutung |
|---|---|
| 200 | Analyse durchgeführt. Antwortet die Seite selbst mit HTTP ≥ 400, steht das in `http_status`, und das Frontend zeigt eine Warnung. |
| 400 | URL abgelehnt: ungültig, Domain nicht gefunden oder interne Adresse |
| 429 | Rate-Limit überschritten (Header `Retry-After`) |
| 502 | Seite nicht erreichbar: Timeout, Verbindung abgelehnt, ungültiges SSL-Zertifikat oder Weiterleitungsschleife |

`GET /api/health` gibt `{"status": "ok"}` zurück.

## Projektstruktur

```
backend/app/
  main.py            FastAPI-App, CORS
  routes.py          /api/analyze, /api/health, Erreichbarkeitsprüfung
  safe_url.py        SSRF-Schutz
  rate_limit.py      Rate-Limiting
  schemas.py         Pydantic-Modelle
  analyzer/          seo.py, performance.py, security.py, content.py, privacy.py
backend/tests/       pytest-Tests (offline)
frontend/src/
  App.tsx, api.ts, types.ts
  components/        Eingabe, Ergebnis-Karten, Export, pdf/ReportPDF.tsx
```

`Website-Checker_von_geplanter_Webseite/` enthält die zugehörige Marketing-Seite (statisches HTML) und ist nicht Teil der App.

## Lizenz

R.U.N. ist freie Software und steht unter der **GNU General Public License, Version 3** (GPL-3.0). Den vollständigen Text finden Sie in der Datei [`LICENSE`](LICENSE).

Sie dürfen das Programm nutzen, untersuchen, verändern und weitergeben. Wer eine veränderte Version weitergibt, muss sie ebenfalls unter der GPL v3 veröffentlichen und den Quellcode bereitstellen. Das Programm kommt ohne jede Gewährleistung.

Name „R.U.N. – Rapid URL Navigator“, Logos und Markenauftritt sowie das Logo der Dennis Rapp IT-Agency sind von der Lizenz nicht umfasst. Für abgeleitete Versionen bitte ein eigenes Erscheinungsbild verwenden.

## Zusammenarbeit

Beiträge sind willkommen, ob Fehlerbericht, Verbesserungsvorschlag oder Code.

- **Fehler und Ideen:** bitte als [Issue](../../issues) anlegen, möglichst mit der geprüften URL (sofern öffentlich), erwartetem und tatsächlichem Verhalten.
- **Code-Beiträge:** Repository forken, einen Branch pro Änderung anlegen und einen Pull Request gegen `main` öffnen. Bei größeren Änderungen vorher bitte ein Issue zur Abstimmung eröffnen.
- **Tests:** Neue oder geänderte Prüfungen brauchen einen passenden Test (`cd backend && pytest`). Die Tests laufen offline.
- **Lizenz der Beiträge:** Mit einem Pull Request stimmen Sie zu, dass Ihr Beitrag unter der GPL v3 veröffentlicht wird.
- **Sicherheitslücken** (z. B. SSRF-Umgehung) bitte nicht öffentlich melden, sondern per E-Mail an [info@dennisrapp.com](mailto:info@dennisrapp.com).

Für Fragen, individuelle Anpassungen oder Unterstützung bei Betrieb und Weiterentwicklung erreichen Sie die [Dennis Rapp IT-Agency](https://dennisrapp.com) unter [info@dennisrapp.com](mailto:info@dennisrapp.com).

---

<p align="center">
  <a href="https://dennisrapp.com"><img src="docs/agency-logo.png" alt="Dennis Rapp IT-Agency" width="48" height="48"></a><br>
  © Dennis Rapp IT-Agency · <a href="LICENSE">GPL v3</a>
</p>
