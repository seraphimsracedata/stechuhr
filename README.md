# Stechuhr – RFID-Zeiterfassung mit ESP32, Flask und MariaDB

Eine Stechuhr für Auszubildende und Mitarbeitende: Man hält einen RFID-Chip an ein ESP32-Terminal,
die Zeit landet in einer MariaDB-Datenbank, und im Webinterface sieht jede Person ihr Zeit- und
Überstundenkonto. Ausbilder und Admins verwalten Anwesenheiten, Nachträge, Berufsschultage und Berichte.

Entstanden als Projekt in der Ausbildung zum Fachinformatiker für Systemintegration.
Projektteam: **Hattie** ([seraphimsracedata](https://github.com/seraphimsracedata)) und **M.S.**

---

## Funktionen

**Stempeln**
- ESP32 mit RC522-Leser, OLED-Display, Buzzer und LEDs (rot/grün)
- REST-Endpunkt `POST /api/stempeln` mit `{"uid": "..."}` – legt „Kommen“ an oder trägt „Gehen“ ein
- Der Endpunkt nimmt nur Anfragen aus dem lokalen Netz an, nie über einen Tunnel aus dem Internet

**Webinterface**
- Eigener Login für jede Person, Rollen `ma`, `ausbilder`, `admin`
- Startpasswort für alle, beim ersten Login muss ein eigenes gesetzt werden
- Passwörter sind nirgends einsehbar; zurücksetzen geht **nur im Datenbank-Terminal**, auch nicht für den Admin
  (Schutz, falls ein Admin-Konto übernommen wird)
- Dashboard: Überstundenkonto (inkl. freie Tage), Zeitkonto (heute / Monat / Soll), Anwesenheit, geplante Abwesenheiten
- Seite „Wer ist da?“ mit Status: Anwesend, Abwesend, Home Office, Externer Termin, Berufsschule, Praktikum, Krank
- Nachträge (Status oder vergessene Stempel) müssen von Ausbilder oder Admin bestätigt werden
- Berufsschultage pro Ausbildungsgruppe (mit Schulende), Schulzeit und Weg zur Arbeit werden angerechnet
- Berichte mit frei wählbarem Zeitraum, Excel-Export für Admins
- Dunkler und heller Modus, mobile Ansicht

**Regeln** (oben in `backend/app.py` einstellbar)
- Beginn 7:30, 30 Min. Pause pro Arbeitstag
- Ab 20 Uhr wird nicht mehr gezählt, offene Einträge werden automatisch ausgestempelt
- Freitags höchstens 5 Stunden Soll
- Verkürzte Arbeitszeit pro Person, mit Verlauf (alte Tage behalten ihren alten Wert)
- Admin kann ein Überstundenkonto auf 0 setzen, die Stempel bleiben für Berichte erhalten

**Sicherheit**
- CSRF-Token für alle Formulare, Sitzungen 8 Stunden
- Nach 5 Fehlversuchen beim Login 5 Minuten Sperre
- Eigener DB-Benutzer ohne Root-Rechte, Zugangsdaten nur als Umgebungsvariablen

---

## Aufbau

```
 RFID-Chip
    │
 ┌──▼───────────────┐   HTTP POST /api/stempeln   ┌──────────────────────┐      ┌──────────────┐
 │ ESP32 + RC522    │ ──────────────────────────► │ Flask-Backend        │ ───► │ MariaDB      │
 │ W5500 (LAN)      │      {"uid": "..."}         │ (Waitress, Port 5000)│      │ "stechuhr"   │
 │ OLED, Buzzer, LED│ ◄────────────────────────── │ systemd-Dienst       │      └──────────────┘
 └──────────────────┘   {"name", "aktion"}        └──────────▲───────────┘
                                                             │ Browser (Login)
                                                       Mitarbeitende / Ausbilder / Admin
```

## Projektstruktur

```
backend/                 Flask-App
  app.py                 Routen, Zeitlogik, Stempel-API, Excel-Export
  init_passwords.py      Einmalig: Startpasswort, Logins und ersten Admin festlegen
  requirements.txt
  templates/             Jinja-Templates (Dashboard, Anwesenheit, Bericht, Verwaltung, Login)
  static/                CSS und Logo (logo.svg ist ein Platzhalter)
datenbank/
  01_grundschema.sql     Tabellen mitarbeiter, arbeitszeiten, View tagessaldo
  02_erweiterung_v2.sql  Logins, Rollen, Status, Nachträge, Abwesenheiten, Stundenplan
esp32/
  stechuhr_lan/          Terminal mit W5500-Ethernet, OLED, Buzzer, LEDs, Uhrzeit per NTP
  stechuhr_wlan_http/    Einfache WLAN-Variante, die per HTTP an die API stempelt
deploy/
  install.sh             Installation von v2 auf einem Linux-Server
  update.sh              Update mit Sicherung und automatischem Zurückrollen
.env.example             Vorlage für die Zugangsdaten
```

---

## Hardware

| Bauteil | ESP32-Pin |
|---|---|
| RC522 SDA/SS | GPIO 5 |
| RC522 RST | GPIO 27 |
| SPI SCK / MISO / MOSI (RC522 + W5500) | GPIO 18 / 19 / 23 |
| W5500 CS | GPIO 15 |
| OLED SSD1306 (I²C) SDA / SCL | GPIO 21 / 22 |
| Buzzer | GPIO 14 |
| LED rot / grün | GPIO 33 / 32 |

RC522 an **3,3 V**, nicht an 5 V. Benötigte Bibliotheken: MFRC522, Ethernet, Adafruit GFX, Adafruit SSD1306.

> **Stand ESP32:** `stechuhr_lan` stempelt bisher nur lokal im Sketch (Anzeige von Kommen, Gehen und Arbeitszeit).
> Die Anbindung an `/api/stempeln` gibt es schon in `stechuhr_wlan_http`; für die LAN-Variante steht sie noch aus.
> Die Karten-UID muss in der Datenbank im gleichen Format stehen, in dem der Sketch sie sendet.

**Platzhalter:** Vor dem Hochladen auf den ESP32 alle `xxxxx` (Karten-UIDs, MAC, IP-Adressen) und
`[Voller Name]` durch die eigenen Werte ersetzen. Vorher lässt sich der Sketch nicht kompilieren.

---

## Installation (Linux-Server, z. B. Linux Mint)

```bash
sudo apt install -y mariadb-server python3-venv
sudo timedatectl set-timezone Europe/Berlin          # Stempelzeit kommt vom Server

# Datenbank
sudo mariadb < datenbank/01_grundschema.sql
sudo mariadb stechuhr < datenbank/02_erweiterung_v2.sql
sudo mariadb -e "CREATE USER 'stechuhr_v2'@'localhost' IDENTIFIED BY 'SICHERES_PASSWORT';
                 GRANT SELECT, INSERT, UPDATE, DELETE ON stechuhr.* TO 'stechuhr_v2'@'localhost';"

# Backend
sudo mkdir -p /opt/stechuhr_v2 && sudo cp -r backend/* /opt/stechuhr_v2/
sudo python3 -m venv /opt/stechuhr_v2/venv
sudo /opt/stechuhr_v2/venv/bin/pip install -r /opt/stechuhr_v2/requirements.txt

# Zugangsdaten
sudo cp .env.example /etc/stechuhr_v2.env
sudo nano /etc/stechuhr_v2.env                       # DB_PASS und STECHUHR_SECRET eintragen
sudo chmod 600 /etc/stechuhr_v2.env

# Startpasswort, Logins und ersten Admin festlegen
cd /opt/stechuhr_v2 && sudo bash -c 'set -a; . /etc/stechuhr_v2.env; set +a; venv/bin/python init_passwords.py'
```

Als Dienst (`/etc/systemd/system/stechuhr.service`):

```ini
[Unit]
Description=Stechuhr Backend
After=network.target mariadb.service

[Service]
WorkingDirectory=/opt/stechuhr_v2
EnvironmentFile=/etc/stechuhr_v2.env
ExecStart=/opt/stechuhr_v2/venv/bin/waitress-serve --listen=0.0.0.0:5000 app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now stechuhr
```

Wichtig: nur **ein** Prozess, weil das automatische Ausstempeln um 20 Uhr in einem Hintergrund-Thread läuft.

Für spätere Versionen: `backend/` als `stechuhr_v2/` in eine `stechuhr_v2_<datum>.zip` packen, neben
`deploy/update.sh` legen und `sudo bash update.sh` ausführen. Das Skript sichert vorher die Datenbank und
stellt den alten Stand wieder her, falls die neue Version nicht startet.

### Lokal testen (Windows, cmd)

```bat
cd backend
python -m venv venv && venv\Scripts\pip install -r requirements.txt
set DB_USER=stechuhr_v2
set DB_PASS=...
set STECHUHR_SECRET=...
venv\Scripts\waitress-serve --listen=127.0.0.1:5000 app:app
```

Stempeln ohne Hardware testen (zweimal ausführen = Kommen, dann Gehen):

```bash
curl -X POST http://localhost:5000/api/stempeln -H "Content-Type: application/json" -d '{"uid":"xxxxx"}'
```

---

## Passwort zurücksetzen (nur im Terminal)

```sql
-- sudo mariadb stechuhr
UPDATE mitarbeiter
   SET pw_hash = (SELECT wert FROM einstellungen WHERE schluessel = 'standard_pw_hash'),
       muss_pw_aendern = 1
 WHERE name = '[Voller Name]';
```

Die Person meldet sich danach mit dem Startpasswort an und muss sofort ein neues setzen.

---

## Technik

Python 3 · Flask · Waitress · PyMySQL · openpyxl · MariaDB 10.11 · ESP32 (Arduino) · MFRC522 · W5500 · SSD1306 · systemd · Linux Mint
