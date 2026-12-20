#!/usr/bin/env bash
# Stechuhr v2 auf einem Linux-Server installieren (getestet mit Linux Mint).
# Vorbereitung: Grundschema einspielen (sudo mariadb < datenbank/01_grundschema.sql) und den
# Dienst "stechuhr" wie in der README einrichten. Dann den Ordner backend/ als stechuhr_v2/ in eine
# ZIP packen (stechuhr_v2_<datum>.zip) und neben dieses Skript legen.
# Aufruf im Ordner mit diesem Skript und der ZIP:   sudo bash install.sh
# Macht: DB-Sicherung, Dateien nach /opt/stechuhr_v2, Python-Pakete, Datenbank-Erweiterung, eigener DB-Benutzer,
# Logins/Admin festlegen, Dienst "stechuhr" auf v2 umstellen (gleicher Port wie v1).
set -euo pipefail

ZIEL=/opt/stechuhr_v2
ENVDATEI=/etc/stechuhr_v2.env
DIENST=stechuhr
PORT=5000                      # Port von v1, den der ESP32 benutzt
HIER="$(cd "$(dirname "$0")" && pwd)"
ZIP="$(ls -1 "$HIER"/stechuhr_v2_*.zip 2>/dev/null | sort | tail -n1 || true)"
STEMPEL="$(date +%F_%H%M)"
SCHEMA="$HIER/../datenbank/02_erweiterung_v2.sql"          # aus dem Repo (deploy/../datenbank)
[ -f "$SCHEMA" ] || SCHEMA="$HIER/02_erweiterung_v2.sql"     # oder neben dieses Skript gelegt

schritt() { echo; echo "==> $*"; }
fehler()  { echo; echo "FEHLER: $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fehler "Bitte mit sudo starten:  sudo bash install.sh"
[ -n "$ZIP" ] || fehler "Keine stechuhr_v2_*.zip neben diesem Skript gefunden."
[ -f "$SCHEMA" ] || fehler "02_erweiterung_v2.sql nicht gefunden (Repo-Ordner datenbank/ oder neben dem Skript)."
command -v mariadb >/dev/null || fehler "mariadb nicht gefunden."
python3 -c "import venv, ensurepip" 2>/dev/null || fehler "python3-venv fehlt. Erst ausführen:  sudo apt install python3-venv"

schritt "Bisherigen Dienst ansehen"
DIENSTDATEI="$(systemctl show -p FragmentPath --value "$DIENST" 2>/dev/null || true)"
[ -n "$DIENSTDATEI" ] && [ -f "$DIENSTDATEI" ] || fehler "Dienst '$DIENST' nicht gefunden. Erst den Dienst einrichten (siehe README)."
systemctl cat "$DIENST" | grep -E '^(WorkingDirectory|ExecStart|User)=' | sed -E 's/(PASS[A-Z_]*=)[^ ]*/\1***/' || true
echo "Dienstdatei: $DIENSTDATEI"
read -r -p "Weiter mit der Installation? [j/N] " ok; [ "$ok" = "j" ] || [ "$ok" = "J" ] || fehler "Abgebrochen, nichts geändert."

schritt "Datenbank sichern"
mkdir -p /root/stechuhr_sicherung
mysqldump stechuhr > "/root/stechuhr_sicherung/stechuhr_$STEMPEL.sql"
cp "$DIENSTDATEI" "/root/stechuhr_sicherung/$DIENST.service_$STEMPEL"
echo "Gesichert in /root/stechuhr_sicherung/"

schritt "Dateien nach $ZIEL kopieren"
if [ -d "$ZIEL" ]; then mv "$ZIEL" "${ZIEL}_alt_$STEMPEL"; echo "Vorhandener Ordner verschoben nach ${ZIEL}_alt_$STEMPEL"; fi
python3 -m zipfile -e "$ZIP" /opt/
[ -f "$ZIEL/app.py" ] || fehler "app.py fehlt nach dem Entpacken."

schritt "Python-Pakete installieren (braucht Internet)"
python3 -m venv "$ZIEL/venv"
"$ZIEL/venv/bin/pip" install --quiet -r "$ZIEL/requirements.txt"

schritt "Datenbank erweitern (02_erweiterung_v2.sql, löscht nichts)"
mariadb stechuhr < "$SCHEMA"

schritt "Eigenen DB-Benutzer und Zugangsdatei anlegen"
if [ -f "$ENVDATEI" ]; then
  echo "$ENVDATEI gibt es schon, wird weiterverwendet."
else
  DBPW="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  mariadb -e "CREATE USER IF NOT EXISTS 'stechuhr_v2'@'localhost' IDENTIFIED BY '$DBPW';
              ALTER USER 'stechuhr_v2'@'localhost' IDENTIFIED BY '$DBPW';
              GRANT SELECT, INSERT, UPDATE, DELETE ON stechuhr.* TO 'stechuhr_v2'@'localhost';"
  umask 077
  printf 'DB_USER=stechuhr_v2\nDB_PASS=%s\nSTECHUHR_SECRET=%s\n' "$DBPW" "$SECRET" > "$ENVDATEI"
  chmod 600 "$ENVDATEI"
  echo "Zugangsdaten in $ENVDATEI (nur für root lesbar)."
fi

schritt "Standardpasswort, Logins und ersten Admin festlegen"
( set -a; . "$ENVDATEI"; set +a; cd "$ZIEL"; "$ZIEL/venv/bin/python" init_passwords.py )

schritt "Dienst auf Version 2 umstellen"
mkdir -p "/etc/systemd/system/$DIENST.service.d"
cat > "/etc/systemd/system/$DIENST.service.d/v2.conf" <<EOF
[Service]
WorkingDirectory=$ZIEL
EnvironmentFile=$ENVDATEI
ExecStart=
ExecStart=$ZIEL/venv/bin/waitress-serve --listen=0.0.0.0:$PORT app:app
EOF
systemctl daemon-reload
systemctl restart "$DIENST"
sleep 3

schritt "Prüfen"
if systemctl is-active --quiet "$DIENST" && python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:$PORT/login', timeout=5)"; then
  IP="$(hostname -I | awk '{print $1}')"
  echo "FERTIG. Version 2 läuft:  http://$IP:$PORT/login"
else
  echo "Version 2 startet nicht. Letzte Meldungen:"; journalctl -u "$DIENST" -n 25 --no-pager || true
  echo; echo "Alter Stand: ${ZIEL}_alt_* und /root/stechuhr_sicherung/"
  exit 1
fi
