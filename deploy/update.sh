#!/usr/bin/env bash
# UPDATE der Stechuhr v2 auf dem Server (Linux Mint).
# Aufruf im Ordner mit diesem Skript:   sudo bash update.sh
# Macht: Datenbank sichern, neuen Code nach /opt/stechuhr_v2 (alter Code bleibt als Sicherung),
#        Datenbank erweitern (löscht nichts), Dienst neu starten, Tunnel prüfen.
# Die Daten auf dem Server bleiben erhalten – es wird KEIN alter Datenstand eingespielt.
set -euo pipefail

ZIEL=/opt/stechuhr_v2
ENVDATEI=/etc/stechuhr_v2.env
DIENST=stechuhr
PORT=5000
HIER="$(cd "$(dirname "$0")" && pwd)"
ZIP="$(ls -1 "$HIER"/stechuhr_v2_*.zip 2>/dev/null | sort | tail -n1 || true)"
STEMPEL="$(date +%F_%H%M%S)"
SCHEMA="$HIER/../datenbank/02_erweiterung_v2.sql"          # aus dem Repo (deploy/../datenbank)
[ -f "$SCHEMA" ] || SCHEMA="$HIER/02_erweiterung_v2.sql"     # oder neben dieses Skript gelegt

schritt() { echo; echo "==> $*"; }
fehler()  { echo; echo "FEHLER: $*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fehler "Bitte mit sudo starten:  sudo bash update.sh"
[ -n "$ZIP" ] || fehler "stechuhr_v2_*.zip fehlt im Ordner $HIER"
[ -f "$SCHEMA" ] || fehler "02_erweiterung_v2.sql nicht gefunden (Repo-Ordner datenbank/ oder neben dem Skript)."
[ -f "$ENVDATEI" ] || fehler "$ENVDATEI fehlt – Version 2 ist auf diesem Server noch nicht installiert."
[ -f "$ZIEL/app.py" ] || fehler "$ZIEL/app.py fehlt – Version 2 ist auf diesem Server noch nicht installiert."
systemctl cat "$DIENST" >/dev/null 2>&1 || fehler "Dienst '$DIENST' nicht gefunden."
command -v mariadb >/dev/null || fehler "mariadb nicht gefunden."
echo "Paket: $(basename "$ZIP")"

schritt "Datenbank sichern"
mkdir -p /root/stechuhr_sicherung
mysqldump stechuhr > "/root/stechuhr_sicherung/vor_update_$STEMPEL.sql"
echo "Gesichert: /root/stechuhr_sicherung/vor_update_$STEMPEL.sql"

schritt "Neuen Code auspacken und prüfen"
NEU="$(mktemp -d)"
python3 -m zipfile -e "$ZIP" "$NEU/"
[ -f "$NEU/stechuhr_v2/app.py" ] || fehler "app.py fehlt in der ZIP – nichts geändert."

schritt "Code austauschen"
ALT="${ZIEL}_alt_$STEMPEL"
systemctl stop "$DIENST"
mv "$ZIEL" "$ALT"
mv "$NEU/stechuhr_v2" "$ZIEL"
rm -rf "$NEU"
mv "$ALT/venv" "$ZIEL/venv"          # Python-Umgebung weiterverwenden
"$ZIEL/venv/bin/pip" install --quiet -r "$ZIEL/requirements.txt" \
  || echo "Hinweis: pip konnte nichts nachinstallieren (kein Internet?) – vorhandene Pakete werden benutzt."
echo "Alter Code liegt in $ALT"

zurueck() {
  echo "Stelle den alten Stand wieder her ..."
  systemctl stop "$DIENST" || true
  mv "$ZIEL/venv" "$ALT/venv"
  rm -rf "$ZIEL"
  mv "$ALT" "$ZIEL"
  systemctl start "$DIENST" || true
}

schritt "Datenbank erweitern (02_erweiterung_v2.sql, löscht nichts)"
mariadb stechuhr < "$SCHEMA" || { zurueck; fehler "Datenbank-Erweiterung fehlgeschlagen – alter Stand wiederhergestellt."; }

schritt "Dienst starten"
systemctl start "$DIENST"
OK=0
for i in $(seq 1 10); do
  sleep 2
  if python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:$PORT/login', timeout=5)" 2>/dev/null; then OK=1; break; fi
done
if [ "$OK" -ne 1 ]; then
  journalctl -u "$DIENST" -n 25 --no-pager || true
  zurueck
  fehler "Neue Version startet nicht (Meldungen oben) – alter Stand wiederhergestellt, Stechuhr läuft weiter."
fi
echo "Stechuhr läuft: http://$(hostname -I | awk '{print $1}'):$PORT"

schritt "Tunnel prüfen (nur falls cloudflared eingerichtet ist)"
if ! systemctl cat cloudflared >/dev/null 2>&1; then
  echo "Kein cloudflared-Dienst – übersprungen."
elif systemctl is-active --quiet cloudflared; then
  echo "Tunnel (cloudflared) läuft."
else
  systemctl restart cloudflared || true
  sleep 3
  systemctl is-active --quiet cloudflared && echo "Tunnel neu gestartet." \
    || echo "WARNUNG: Tunnel läuft nicht (sudo journalctl -u cloudflared -n 25). Intern läuft die Stechuhr."
fi

TZ_SERVER="$(timedatectl show -p Timezone --value 2>/dev/null || true)"
if [ -n "$TZ_SERVER" ] && [ "$TZ_SERVER" != "Europe/Berlin" ]; then
  echo
  echo "HINWEIS: Zeitzone des Servers ist '$TZ_SERVER', nicht Europe/Berlin – Stempelzeiten wären verschoben."
  echo "         Ändern mit: sudo timedatectl set-timezone Europe/Berlin"
fi

echo
echo "FERTIG. Update eingespielt."
echo "  Intern:  http://$(hostname -I | awk '{print $1}'):$PORT"
echo "Zurück zum alten Stand:  sudo systemctl stop $DIENST && sudo mv $ZIEL/venv $ALT/ && sudo rm -rf $ZIEL && sudo mv $ALT $ZIEL && sudo systemctl start $DIENST"
