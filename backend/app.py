# -*- coding: utf-8 -*-
"""Stechuhr v2 – Flask-Backend (Login, Dashboard, Berichte, Excel-Export, Stempel-API)."""
import io, ipaddress, json, os, re, secrets, threading, time
from datetime import date, datetime, time as dtime, timedelta
from functools import wraps

import pymysql, pymysql.cursors
from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, send_file, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

# ---------- Regeln (hier anpassen) ----------
ENDE_TAG = dtime(20, 0)        # ab 20 Uhr wird nicht mehr gezählt, automatisch ausgestempelt; bis dahin
                               # gibt es für alle (auch mit Verkürzung) Überstunden, auch freitags nach 13 Uhr
BEGINN = dtime(7, 30)          # Beginn des Ausbildungstags
MAX_FREITAG_H = 5.0            # freitags höchstens 5 Stunden (7:30–13:00 abzüglich Pause)
PAUSE_H = 0.5                  # 30 Min. Pause werden an jedem Tag mit Arbeitszeit abgezogen (7:30–16:00 = 8 Std.)
STATUS = ["Anwesend", "Abwesend", "Home Office", "Externer Termin", "Berufsschule", "Praktikum", "Krank"]
GUTGESCHRIEBEN = {"Home Office", "Externer Termin", "Berufsschule", "Praktikum", "Krank"}  # Soll gilt als erfüllt
EXTERN = {"Home Office", "Externer Termin", "Berufsschule", "Praktikum"}   # arbeitet, aber nicht vor Ort
SOLL_AUSWAHL = [8, 7.5, 7, 6.5, 6, 5.5, 5, 4, 3]   # Tagesarbeitszeit (Std.), angezeigt als Feierabend (8 = bis 16:00)
NACHTRAG_TOLERANZ = timedelta(minutes=15)   # weiter zurückdatierte Einträge gelten als Nachtrag
WEG_ZUR_ARBEIT = timedelta(minutes=30)      # Zeit zwischen Schulende und Einstempeln zählt mit, höchstens so lange
ROLLEN = ("ma", "ausbilder", "admin")
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

DB = dict(host=os.environ.get("DB_HOST", "localhost"), user=os.environ.get("DB_USER", "stechuhr"),
          password=os.environ.get("DB_PASS", ""), database=os.environ.get("DB_NAME", "stechuhr"),
          charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor, autocommit=True)

app = Flask(__name__)
app.secret_key = os.environ["STECHUHR_SECRET"]   # Pflicht: lange Zufallszeichenfolge
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=8))


# ---------- Datenbank ----------
def q(sql, args=(), one=False):
    c = pymysql.connect(**DB)
    try:
        with c.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchone() if one else cur.fetchall()
    finally:
        c.close()


def x(sql, args=()):
    c = pymysql.connect(**DB)
    try:
        with c.cursor() as cur:
            cur.execute(sql, args)
            return cur.lastrowid
    finally:
        c.close()


# ---------- Zeitlogik ----------
def ende(tag):
    """Ende der Zählung: 20 Uhr (auch freitags und bei Verkürzung, für Überstunden)."""
    return datetime.combine(tag, ENDE_TAG)


def gezaehlt_min(kommen, gehen, jetzt):
    end = min(gehen or jetzt, ende(kommen.date()))
    return max(0.0, (end - kommen).total_seconds() / 60)


def auto_ausstempeln():
    """Offene Einträge um 20 Uhr automatisch beenden."""
    jetzt = datetime.now()
    for r in q("SELECT id, kommen FROM arbeitszeiten WHERE gehen IS NULL"):
        e = ende(r["kommen"].date())
        if jetzt >= e:
            x("UPDATE arbeitszeiten SET gehen=%s WHERE id=%s", (max(e, r["kommen"]), r["id"]))


def _waechter():
    while True:
        try:
            auto_ausstempeln()
        except Exception:
            pass
        time.sleep(60)


threading.Thread(target=_waechter, daemon=True).start()


def soll_am(soll_tag, d):
    """Tagessoll; freitags bis 13 Uhr (wer z. B. bis 14 Uhr bleibt, bleibt freitags komplett = 5 Std.)."""
    return min(soll_tag, MAX_FREITAG_H) if d.weekday() == 4 else soll_tag


def soll_verlauf(mid):
    """Änderungen der Tagesarbeitszeit als [(gültig ab, Std.)], älteste zuerst."""
    try:
        zeilen = q("SELECT ab, soll FROM arbeitszeit_verlauf WHERE mitarbeiter_id=%s ORDER BY ab, id", (mid,))
    except pymysql.err.ProgrammingError:   # Tabelle fehlt noch (schema.sql nicht ausgeführt)
        return []
    return [(r["ab"], float(r["soll"])) for r in zeilen]


def soll_fuer(verlauf, basis, d):
    """Tagesarbeitszeit an Tag d; ohne Verlauf gilt der Wert aus der Mitarbeitertabelle."""
    s = verlauf[0][1] if verlauf else basis
    for ab, v in verlauf:
        if ab > d:
            break
        s = v
    return s


def schultage_laden():
    """Feste Berufsschultage je Ausbildungsgruppe: {"FISI-24": {"0": "13:15", "3": ""}} (0 = Montag,
    Uhrzeit = Schulende, leer = ganzer Tag)."""
    r = q("SELECT wert FROM einstellungen WHERE schluessel='schultage'", one=True)
    try:
        return json.loads(r["wert"]) if r else {}
    except ValueError:
        return {}


def schulzeiten(alle, gruppe):
    """{Wochentag: Schulende als time oder None für ganzen Tag} für eine Gruppe."""
    plan = alle.get(gruppe or "", {})
    if isinstance(plan, list):   # altes Format: nur Wochentage
        plan = {str(t): "" for t in plan}
    res = {}
    for t, bis in plan.items():
        try:
            res[int(t)] = dtime.fromisoformat(bis) if bis else None
        except ValueError:
            res[int(t)] = None
    return res


def tage_berechnen(m, von, bis):
    jetzt = datetime.now()
    heute = jetzt.date()
    bis = min(bis, heute)
    if von > bis:
        return []
    verlauf, basis = soll_verlauf(m["id"]), float(m["soll_stunden_tag"] or 8)
    def soll_tag_am(tag):   # Änderungen der Verkürzung gelten erst ab ihrem Datum
        return soll_fuer(verlauf, basis, tag)
    zeiten = q("SELECT kommen, gehen FROM arbeitszeiten WHERE mitarbeiter_id=%s AND kommen>=%s AND kommen<%s "
               "ORDER BY kommen", (m["id"], von, bis + timedelta(days=1)))
    roh, erste, letzte = {}, {}, {}   # roh = gestempelte Stunden vor Pausenabzug
    for z in zeiten:
        d = z["kommen"].date()
        roh[d] = roh.get(d, 0) + gezaehlt_min(z["kommen"], z["gehen"], jetzt) / 60
        erste.setdefault(d, z["kommen"])
        letzte[d] = min(z["gehen"], ende(d)) if z["gehen"] else None

    def netto(brutto):   # Pause abziehen
        return max(0.0, brutto - PAUSE_H) if brutto > 0 else 0.0
    gutschrift, gesetzt = {}, set()
    for s in q("SELECT datum, status FROM status_log WHERE mitarbeiter_id=%s AND datum BETWEEN %s AND %s "
               "AND bestaetigt=1 ORDER BY id", (m["id"], von, bis)):
        if s["status"] != "Abwesend":
            gesetzt.add(s["datum"])
        if s["status"] in GUTGESCHRIEBEN:
            gutschrift[s["datum"]] = s["status"]
        elif s["status"] != "Abwesend":   # Abmelden am Tagesende nimmt eine Gutschrift (z. B. Home Office) nicht zurück
            gutschrift.pop(s["datum"], None)
    abw = q("SELECT art, von, bis FROM geplante_abwesenheit WHERE mitarbeiter_id=%s AND von<=%s AND bis>=%s",
            (m["id"], bis, von))
    plan = schulzeiten(schultage_laden(), m.get("gruppe"))
    tage, d = [], von
    while d <= bis:
        wt = d.weekday()
        if wt < 5 or roh.get(d):
            soll = soll_am(soll_tag_am(d), d) if wt < 5 else 0.0
            grund = gutschrift.get(d)
            brutto = roh.get(d, 0.0)
            erfuellt = bool(grund)          # Soll gilt als erfüllt (Home Office, Krank ...)
            # Berufsschule (fester Schultag der Gruppe ohne anderen Status, oder bestätigter Status):
            # Schulzeit ab 7:30 zählt als Arbeitszeit, danach gestempelte Zeit kommt dazu
            schule = (wt in plan and d not in gesetzt) or grund == "Berufsschule"
            if schule:
                schule_bis = plan.get(wt)
                if erste.get(d):                       # nach der Schule eingestempelt: Weg zählt mit
                    k = erste[d].time()
                    if schule_bis:
                        weg_max = (datetime.combine(d, schule_bis) + WEG_ZUR_ARBEIT).time()
                        schule_bis = min(k, weg_max)
                    else:
                        schule_bis = k
                if schule_bis:
                    beginn = datetime.combine(d, BEGINN)
                    s_ende = min(datetime.combine(d, schule_bis), jetzt)
                    schul_h = max(0.0, (s_ende - beginn).total_seconds() / 3600)
                    brutto += schul_h
                    # ab 7:30 gestempelt (z. B. Ferien): normaler Arbeitstag ohne Schulzeit
                    grund = f"Berufsschule bis {schule_bis:%H:%M}" if schul_h > 0 else None
                    erfuellt = False
                else:                                  # ganzer Schultag ohne Stempel
                    grund, erfuellt = "Berufsschule", True
            for a in abw:
                if a["von"] <= d <= a["bis"]:
                    grund, erfuellt = a["art"], True
            i = netto(brutto)
            eff = 0.0 if erfuellt else soll   # volles Tagessoll ab dem Morgen, auch am laufenden Tag
            tage.append(dict(datum=d, kommen=erste.get(d), gehen=letzte.get(d), ist=i, soll=eff,
                             grund=grund, saldo=i - eff))
        d += timedelta(days=1)
    return tage


def summen(tage):
    ist = sum(t["ist"] for t in tage)
    soll = sum(t["soll"] for t in tage)
    return dict(ist=ist, soll=soll, saldo=ist - soll)


def status_aller():
    """Aktueller Status je Mitarbeiter: Auswahl > geplante Abwesenheit > eingestempelt."""
    res, alle, jetzt = {}, schultage_laden(), datetime.now()
    for m in q("SELECT id, gruppe FROM mitarbeiter WHERE aktiv=1"):
        plan = schulzeiten(alle, m["gruppe"])
        heute_schule = jetzt.weekday() in plan and (plan[jetzt.weekday()] is None or jetzt.time() < plan[jetzt.weekday()])
        res[m["id"]] = "Berufsschule" if heute_schule else "–"
    for r in q("SELECT DISTINCT mitarbeiter_id FROM arbeitszeiten WHERE gehen IS NULL"):
        if r["mitarbeiter_id"] in res:
            res[r["mitarbeiter_id"]] = "Anwesend"
    for r in q("SELECT mitarbeiter_id, art FROM geplante_abwesenheit WHERE CURDATE() BETWEEN von AND bis"):
        if r["mitarbeiter_id"] in res:
            res[r["mitarbeiter_id"]] = r["art"]
    for r in q("SELECT mitarbeiter_id, status FROM status_log WHERE datum=CURDATE() AND ab_zeit<=CURTIME() "
               "AND bestaetigt=1 ORDER BY ab_zeit, id"):
        if r["mitarbeiter_id"] in res:
            res[r["mitarbeiter_id"]] = r["status"]
    return res


# ---------- Filter / Helfer ----------
@app.template_filter("feierabend")
def feierabend(soll_h):
    """Tagessoll (Std.) -> Feierabend-Uhrzeit: Beginn + Soll + Pause, z. B. 6 -> 14:00."""
    e = datetime.combine(date.today(), BEGINN) + timedelta(hours=float(soll_h) + PAUSE_H)
    return e.strftime("%H:%M")


@app.template_filter("hm")
def hm(h, vorzeichen=False):
    m = round((h or 0) * 60)
    s = "-" if m < 0 else ("+" if vorzeichen and m > 0 else "")
    m = abs(m)
    return f"{s}{m // 60}:{m % 60:02d}"


@app.template_filter("datum")
def datum_f(d):
    return d.strftime("%d.%m.%Y") if d else ""


@app.template_filter("uhr")
def uhr_f(d):
    return d.strftime("%H:%M") if d else ""


@app.template_filter("tz")
def tz_f(t):
    """TIME-Spalte (kommt von PyMySQL als timedelta) -> HH:MM."""
    m = int(t.total_seconds() // 60) if isinstance(t, timedelta) else t.hour * 60 + t.minute
    return f"{m // 60:02d}:{m % 60:02d}"


@app.template_filter("wt")
def wt_f(d):
    return WOCHENTAGE[d.weekday()]


def leitung(m):
    return m["rolle"] in ("ausbilder", "admin")


def client_ip():
    """Echte Absender-IP. Über einen Cloudflare-Tunnel (cloudflared auf demselben Rechner) kommt jede Anfrage
    von 127.0.0.1, die eigentliche Adresse setzt Cloudflare in CF-Connecting-IP."""
    if request.remote_addr in ("127.0.0.1", "::1") and request.headers.get("CF-Connecting-IP"):
        return request.headers["CF-Connecting-IP"]
    return request.remote_addr


def aus_lokalem_netz():
    """True nur für Anfragen direkt aus dem Firmennetz, nie für Anfragen über den Tunnel."""
    if request.headers.get("CF-Connecting-IP") or request.headers.get("CF-Ray"):
        return False
    try:
        return ipaddress.ip_address(request.remote_addr).is_private
    except ValueError:
        return False


def nur(*rollen):
    def deko(f):
        @wraps(f)
        def w(*a, **k):
            if g.ich["rolle"] not in rollen:
                abort(403)
            return f(*a, **k)
        return w
    return deko


@app.context_processor
def kontext():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return dict(csrf=session["csrf"], ich=getattr(g, "ich", None))


# ---------- Anmeldung ----------
FEHLER = {}   # (ip, login) -> (Anzahl, gesperrt_bis)


@app.before_request
def pruefen():
    if request.endpoint in (None, "static"):
        return
    api = request.path.startswith("/api/")
    if request.method == "POST" and not api and request.endpoint != "login":
        if not secrets.compare_digest(request.form.get("csrf", ""), session.get("csrf", "-")):
            # passiert z. B., wenn im selben Browser inzwischen ein anderer Benutzer angemeldet wurde
            flash("Nicht gespeichert: Die Seite war veraltet oder ein anderer Benutzer hat sich angemeldet. "
                  "Bitte noch einmal versuchen.")
            return redirect(url_for("start") if session.get("mid") else url_for("login"))
    if api or request.endpoint == "login":
        return
    mid = session.get("mid")
    m = q("SELECT * FROM mitarbeiter WHERE id=%s AND aktiv=1", (mid,), True) if mid else None
    if not m:
        session.clear()
        return redirect(url_for("login"))
    g.ich = m
    if m["muss_pw_aendern"] and request.endpoint not in ("passwort", "logout"):
        return redirect(url_for("passwort"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        name = request.form.get("login", "").strip().lower()
        key = (client_ip(), name)
        if FEHLER.get(key, (0, 0))[1] > time.time():
            flash("Zu viele Fehlversuche. Bitte in 5 Minuten noch einmal versuchen.")
            return render_template("login.html")
        m = q("SELECT * FROM mitarbeiter WHERE LOWER(login)=%s AND aktiv=1", (name,), True)
        if m and m["pw_hash"] and check_password_hash(m["pw_hash"], request.form.get("passwort", "")):
            FEHLER.pop(key, None)
            session.clear()
            session["mid"] = m["id"]
            session["csrf"] = secrets.token_hex(16)
            session.permanent = True
            return redirect(url_for("passwort") if m["muss_pw_aendern"] else url_for("start"))
        n = FEHLER.get(key, (0, 0))[0] + 1
        FEHLER[key] = (n, time.time() + 300 if n >= 5 else 0)
        flash("Login oder Passwort stimmt nicht.")
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/passwort", methods=["GET", "POST"])
def passwort():
    ich = g.ich
    if request.method == "POST":
        alt, neu, wdh = (request.form.get(k, "") for k in ("alt", "neu", "wdh"))
        std = q("SELECT wert FROM einstellungen WHERE schluessel='standard_pw_hash'", one=True)
        if not check_password_hash(ich["pw_hash"], alt):
            flash("Das aktuelle Passwort stimmt nicht.")
        elif len(neu) < 8:
            flash("Das neue Passwort braucht mindestens 8 Zeichen.")
        elif neu != wdh:
            flash("Die beiden neuen Passwörter sind verschieden.")
        elif std and check_password_hash(std["wert"], neu):
            flash("Das neue Passwort darf nicht das Standardpasswort sein.")
        else:
            x("UPDATE mitarbeiter SET pw_hash=%s, muss_pw_aendern=0 WHERE id=%s",
              (generate_password_hash(neu), ich["id"]))
            flash("Passwort geändert.")
            return redirect(url_for("start"))
    return render_template("passwort.html", erstes=bool(ich["muss_pw_aendern"]))


# ---------- Dashboard ----------
@app.get("/")
def start():
    ich, heute = g.ich, date.today()
    auto_ausstempeln()
    ziel = ich
    if leitung(ich) and request.args.get("ma", "").isdigit():
        z = q("SELECT * FROM mitarbeiter WHERE id=%s AND aktiv=1", (int(request.args["ma"]),), True)
        ziel = z or ich
    soll_tag = soll_fuer(soll_verlauf(ziel["id"]), float(ziel["soll_stunden_tag"] or 8), heute)
    # Konto beginnt mit dem ersten Stempel ODER dem ersten bestätigten Status (auch ohne Karte)
    anfaenge = [q("SELECT MIN(DATE(kommen)) AS d FROM arbeitszeiten WHERE mitarbeiter_id=%s", (ziel["id"],), True)["d"],
                q("SELECT MIN(datum) AS d FROM status_log WHERE mitarbeiter_id=%s AND bestaetigt=1",
                  (ziel["id"],), True)["d"]]
    erster = min((d for d in anfaenge if d), default=None)
    if erster and ziel.get("konto_ab"):   # Admin hat das Konto auf 0 gesetzt: erst ab diesem Tag zählen
        erster = max(erster, ziel["konto_ab"])
    gesamt = summen(tage_berechnen(ziel, erster, heute)) if erster else dict(ist=0, soll=0, saldo=0)
    tage_monat = tage_berechnen(ziel, heute.replace(day=1), heute)
    heute_ist = next((t["ist"] for t in tage_monat if t["datum"] == heute), 0)
    st = status_aller()
    plan = None
    if leitung(ich) and ziel["gruppe"]:
        plan = q("SELECT inhalt FROM stundenplan WHERE gruppe=%s", (ziel["gruppe"],), True)
    return render_template(
        "dashboard.html", ziel=ziel, fremd=ziel["id"] != ich["id"], leitung=leitung(ich), heute=heute,
        jetzt=datetime.now().strftime("%H:%M"), status_liste=STATUS, status_ziel=st.get(ziel["id"], "–"),
        heute_ist=heute_ist, monat=summen(tage_monat), gesamt=gesamt, soll_tag=soll_tag,
        freitag=min(soll_tag, MAX_FREITAG_H),
        freie_tage=int(gesamt["saldo"] // soll_tag) if gesamt["saldo"] > 0 and soll_tag > 0 else 0,
        plan=plan["inhalt"] if plan else "", extern=EXTERN, wochentage=WOCHENTAGE,
        schultage=schulzeiten(schultage_laden(), ziel["gruppe"]),
        abwesenheiten=q("SELECT a.id, a.art, a.von, a.bis, m.name FROM geplante_abwesenheit a "
                        "JOIN mitarbeiter m ON m.id=a.mitarbeiter_id WHERE a.bis>=CURDATE() ORDER BY a.von"),
        offen=q("SELECT s.id, s.datum, s.ab_zeit, s.status, m.name FROM status_log s JOIN mitarbeiter m "
                "ON m.id=s.mitarbeiter_id WHERE s.bestaetigt=0 ORDER BY s.datum") if leitung(ich) else [],
        zeit_offen=q("SELECT n.id, n.kommen, n.gehen, m.name FROM zeit_nachtrag n JOIN mitarbeiter m "
                     "ON m.id=n.mitarbeiter_id ORDER BY n.kommen") if leitung(ich) else [],
        meine_nachtraege=q("SELECT kommen, gehen FROM zeit_nachtrag WHERE mitarbeiter_id=%s ORDER BY kommen",
                           (ziel["id"],)),
        meine_offenen=q("SELECT datum, ab_zeit, status FROM status_log WHERE mitarbeiter_id=%s AND bestaetigt=0 "
                        "ORDER BY datum, ab_zeit", (ziel["id"],)),
        ma_liste=q("SELECT id, name FROM mitarbeiter WHERE aktiv=1 ORDER BY name"),
        von_min=heute - timedelta(days=365), monatsanfang=heute.replace(day=1), morgen=heute + timedelta(days=1))


def abmelden(mid, ab):
    """Status "Abwesend": offenen Stempel-Eintrag zum angegebenen Zeitpunkt beenden (manuelles Ausstempeln)."""
    x("UPDATE arbeitszeiten SET gehen=%s WHERE mitarbeiter_id=%s AND gehen IS NULL AND kommen<=%s", (ab, mid, ab))


@app.get("/anwesenheit")
def anwesenheit():
    """Eigene Seite "Wer ist da?" für alle: vor Ort zuerst, dann extern (Home Office, Schule ...), dann nicht da."""
    auto_ausstempeln()
    st = status_aller()
    aktuell = [(m, "Nicht da" if st.get(m["id"], "–") == "–" else st[m["id"]]) for m in
               q("SELECT id, name FROM mitarbeiter WHERE aktiv=1 ORDER BY name")]
    aktuell.sort(key=lambda a: 0 if a[1] == "Anwesend" else 1 if a[1] in EXTERN else 2)
    return render_template("anwesenheit.html", aktuell=aktuell, extern=EXTERN, leitung=leitung(g.ich),
                           jetzt=datetime.now().strftime("%H:%M"), status_liste=STATUS,
                           n_da=sum(1 for _, s in aktuell if s == "Anwesend"),
                           n_extern=sum(1 for _, s in aktuell if s in EXTERN))


def _zurueck():
    return redirect(request.referrer or url_for("start"))


@app.post("/status")
def status_setzen():
    ich = g.ich
    s = request.form.get("status")
    if s not in STATUS:
        abort(400)
    try:
        d = date.fromisoformat(request.form.get("datum") or str(date.today()))
        t = dtime.fromisoformat(request.form.get("zeit") or datetime.now().strftime("%H:%M"))   # ohne Uhrzeit: ab jetzt
    except ValueError:
        abort(400)
    ziel = ich["id"]
    if leitung(ich) and request.form.get("ma_id", "").isdigit():
        ziel = int(request.form["ma_id"])
    # Bestätigung nötig: alles mit Gutschrift (Home Office usw., auch am selben Tag) und zurückdatierte Einträge.
    # Ausbilder/Admin brauchen keine Bestätigung.
    nachtrag = not leitung(ich) and (s in GUTGESCHRIEBEN or datetime.combine(d, t) < datetime.now() - NACHTRAG_TOLERANZ)
    x("INSERT INTO status_log (mitarbeiter_id, datum, ab_zeit, status, nachtrag, bestaetigt) "
      "VALUES (%s,%s,%s,%s,%s,%s)", (ziel, d, t, s, int(nachtrag), int(not nachtrag)))
    if s == "Abwesend" and not nachtrag:
        abmelden(ziel, datetime.combine(d, t))
    flash(f"„{s}“ gespeichert. Ausbilder oder Admin müssen es noch bestätigen." if nachtrag
          else "Anwesenheit gespeichert.")
    return _zurueck()


@app.post("/status/<int:i>/bestaetigen")
@nur("ausbilder", "admin")
def status_bestaetigen(i):
    if request.form.get("aktion") == "ablehnen":
        x("DELETE FROM status_log WHERE id=%s AND bestaetigt=0", (i,))
    else:
        x("UPDATE status_log SET bestaetigt=1 WHERE id=%s", (i,))
        s = q("SELECT mitarbeiter_id, datum, ab_zeit, status FROM status_log WHERE id=%s", (i,), True)
        if s and s["status"] == "Abwesend":
            abmelden(s["mitarbeiter_id"], datetime.combine(s["datum"], dtime()) + s["ab_zeit"])
    return _zurueck()


def ueberschneidung(mid, kommen, gehen):
    return q("SELECT id FROM arbeitszeiten WHERE mitarbeiter_id=%s AND kommen<%s AND COALESCE(gehen, NOW())>%s",
             (mid, gehen, kommen), True)


@app.post("/zeit_nachtrag")
def zeit_nachtragen():
    """Arbeitszeit nachtragen, wenn nicht gestempelt werden konnte (Karte vergessen, Leser defekt ...)."""
    ich = g.ich
    try:
        d = date.fromisoformat(request.form["datum"])
        kommen = datetime.combine(d, dtime.fromisoformat(request.form["kommen"]))
        gehen = datetime.combine(d, dtime.fromisoformat(request.form["gehen"]))
    except (KeyError, ValueError):
        abort(400)
    ziel = ich["id"]
    if leitung(ich) and request.form.get("ma_id", "").isdigit():
        ziel = int(request.form["ma_id"])
    if gehen <= kommen or gehen > datetime.now():
        flash("Gehen muss nach Kommen liegen und darf nicht in der Zukunft sein.")
    elif ueberschneidung(ziel, kommen, gehen):
        flash("Für diese Zeit gibt es schon einen Stempel-Eintrag.")
    elif leitung(ich):
        x("INSERT INTO arbeitszeiten (mitarbeiter_id, kommen, gehen) VALUES (%s,%s,%s)", (ziel, kommen, gehen))
        flash("Arbeitszeit eingetragen.")
    else:
        x("INSERT INTO zeit_nachtrag (mitarbeiter_id, kommen, gehen) VALUES (%s,%s,%s)", (ziel, kommen, gehen))
        flash("Nachtrag gespeichert. Ausbilder oder Admin müssen ihn noch bestätigen.")
    return _zurueck()


@app.post("/zeit_nachtrag/<int:i>/bestaetigen")
@nur("ausbilder", "admin")
def zeit_nachtrag_bestaetigen(i):
    n = q("SELECT * FROM zeit_nachtrag WHERE id=%s", (i,), True)
    if n and request.form.get("aktion") != "ablehnen":
        if ueberschneidung(n["mitarbeiter_id"], n["kommen"], n["gehen"]):
            flash("Nicht übernommen: Der Nachtrag überschneidet sich mit einem vorhandenen Stempel-Eintrag.")
            return _zurueck()
        x("INSERT INTO arbeitszeiten (mitarbeiter_id, kommen, gehen) VALUES (%s,%s,%s)",
          (n["mitarbeiter_id"], n["kommen"], n["gehen"]))
    x("DELETE FROM zeit_nachtrag WHERE id=%s", (i,))
    return _zurueck()


@app.post("/ma/<int:i>/entfernen")
@nur("ausbilder", "admin")
def ma_entfernen(i):
    """Bei Kündigung: deaktivieren statt löschen, damit die Zeiten für Nachweise erhalten bleiben."""
    ich = g.ich
    m = q("SELECT id, name, rolle FROM mitarbeiter WHERE id=%s AND aktiv=1", (i,), True)
    if not m or m["id"] == ich["id"] or (ich["rolle"] == "ausbilder" and m["rolle"] != "ma"):
        abort(403)
    x("UPDATE arbeitszeiten SET gehen=%s WHERE mitarbeiter_id=%s AND gehen IS NULL", (datetime.now(), i))
    x("UPDATE mitarbeiter SET aktiv=0, rfid_uid=NULL WHERE id=%s", (i,))   # Karte wird frei für andere
    flash(f"{m['name']} wurde terminiert. Login und Karte sind gesperrt, die Zeiten bleiben gespeichert.")
    return redirect(request.referrer if "/admin" in (request.referrer or "") else url_for("start"))


@app.post("/ma/<int:i>/konto_null")
@nur("admin")
def konto_null(i):
    """Überstundenkonto auf 0 setzen: ab dem Datum wird neu gerechnet, die Stempel bleiben für Berichte erhalten."""
    m = q("SELECT id, name FROM mitarbeiter WHERE id=%s", (i,), True)
    if not m:
        abort(404)
    if request.form.get("aktion") == "rueckgaengig":
        x("UPDATE mitarbeiter SET konto_ab=NULL WHERE id=%s", (i,))
        flash(f"Überstundenkonto von {m['name']} zählt wieder ab dem ersten Stempel.")
        return _zurueck()
    try:
        ab = date.fromisoformat(request.form.get("ab") or date.today().isoformat())
    except ValueError:
        abort(400)
    if ab > date.today() + timedelta(days=1):   # morgen = heute abends nach Feierabend auf 0 setzen
        flash("Das Datum darf höchstens morgen sein.")
        return _zurueck()
    x("UPDATE mitarbeiter SET konto_ab=%s WHERE id=%s", (ab, i))
    flash(f"Überstundenkonto von {m['name']} auf 0 gesetzt, gezählt wird ab {ab:%d.%m.%Y}. "
          "Die Stempel bleiben in den Berichten erhalten.")
    return _zurueck()


@app.post("/abwesenheit")
@nur("ausbilder", "admin")
def abwesenheit_neu():
    try:
        von = date.fromisoformat(request.form["von"])
        bis = date.fromisoformat(request.form["bis"])
        mid = int(request.form["ma_id"])
    except (KeyError, ValueError):
        abort(400)
    art = request.form.get("art", "").strip()[:40]
    if not art or bis < von:
        flash("Bitte Art und einen gültigen Zeitraum angeben.")
        return _zurueck()
    x("INSERT INTO geplante_abwesenheit (mitarbeiter_id, art, von, bis) VALUES (%s,%s,%s,%s)", (mid, art, von, bis))
    return _zurueck()


@app.post("/abwesenheit/<int:i>/loeschen")
@nur("ausbilder", "admin")
def abwesenheit_loeschen(i):
    x("DELETE FROM geplante_abwesenheit WHERE id=%s", (i,))
    return _zurueck()


@app.post("/stundenplan")
@nur("ausbilder", "admin")
def stundenplan_speichern():
    gruppe = request.form.get("gruppe", "").strip()
    if not gruppe:
        abort(400)
    x("REPLACE INTO stundenplan (gruppe, inhalt) VALUES (%s,%s)", (gruppe, request.form.get("inhalt", "")[:5000]))
    alle = schultage_laden()
    plan = {}
    for t in sorted({t for t in request.form.getlist("schultag") if t in ("0", "1", "2", "3", "4")}):
        bis = request.form.get(f"schule_bis_{t}", "").strip()
        try:
            plan[t] = dtime.fromisoformat(bis).strftime("%H:%M") if bis else ""
        except ValueError:
            abort(400)
    if plan:
        alle[gruppe] = plan
    else:
        alle.pop(gruppe, None)
    x("REPLACE INTO einstellungen (schluessel, wert) VALUES ('schultage', %s)", (json.dumps(alle),))
    text = ", ".join(f"{WOCHENTAGE[int(t)]} {'bis ' + b if b else 'ganztags'}" for t, b in plan.items())
    flash(f"Stundenplan gespeichert. Berufsschule: {text or 'keine festen Tage'}.")
    return _zurueck()


# ---------- Berichte ----------
def _bericht_params():
    ich, heute = g.ich, date.today()
    try:
        von = date.fromisoformat(request.args.get("von", "")) if request.args.get("von") else heute.replace(day=1)
        bis = date.fromisoformat(request.args.get("bis", "")) if request.args.get("bis") else heute
    except ValueError:
        abort(400)
    bis = min(bis, heute)
    if von > bis:
        abort(400)
    if leitung(ich):
        sel = request.args.get("ma", str(ich["id"]))
        if sel == "alle":
            ms = q("SELECT * FROM mitarbeiter WHERE aktiv=1 ORDER BY name")
        else:
            ms = q("SELECT * FROM mitarbeiter WHERE id=%s", (int(sel) if sel.isdigit() else ich["id"],))
    else:
        sel = str(ich["id"])
        ms = [ich]
        if von < heute - timedelta(days=366):
            flash("Für den Ausdruck sind höchstens 12 Monate wählbar.")
            von = heute - timedelta(days=365)
    daten = []
    for m in ms:
        tage = tage_berechnen(m, von, bis)
        daten.append(dict(ma=m, tage=tage, summe=summen(tage)))
    return sel, von, bis, daten


@app.get("/bericht")
def bericht():   # Mitarbeiter sehen nur ihre eigenen Zeiten und dürfen nicht drucken
    sel, von, bis, daten = _bericht_params()
    heute = date.today()
    mo = heute - timedelta(days=heute.weekday())
    schnell = [("Diese Woche", mo, mo + timedelta(days=4)),
               ("Letzte Woche", mo - timedelta(days=7), mo - timedelta(days=3)),
               ("Dieser Monat", heute.replace(day=1), heute),
               ("Letzter Monat", (heute.replace(day=1) - timedelta(days=1)).replace(day=1),
                heute.replace(day=1) - timedelta(days=1))]
    return render_template("bericht.html", sel=sel, von=von, bis=bis, daten=daten, schnell=schnell,
                           admin=g.ich["rolle"] == "admin", leitung=leitung(g.ich),
                           ma_liste=q("SELECT id, name FROM mitarbeiter WHERE aktiv=1 ORDER BY name"))


@app.get("/bericht.xlsx")
@nur("admin")
def bericht_xlsx():
    from openpyxl import Workbook
    from openpyxl.styles import Font
    sel, von, bis, daten = _bericht_params()
    wb = Workbook()
    ws = wb.active
    ws.title = "Übersicht"
    ws.append([f"Zeitraum {von:%d.%m.%Y} – {bis:%d.%m.%Y}"])
    ws.append(["Mitarbeiter", "Ist (Std.)", "Soll (Std.)", "Saldo (Std.)"])
    for d in daten:
        ws.append([d["ma"]["name"], round(d["summe"]["ist"], 2), round(d["summe"]["soll"], 2),
                   round(d["summe"]["saldo"], 2)])
    for c in ws[2]:
        c.font = Font(bold=True)
    benutzt = {"Übersicht"}
    for d in daten:
        titel = re.sub(r"[\[\]:*?/\\]", "", d["ma"]["name"])[:28] or "MA"
        while titel in benutzt:
            titel = titel[:25] + f"-{d['ma']['id']}"
        benutzt.add(titel)
        w = wb.create_sheet(titel)
        w.append(["Datum", "Tag", "Kommen", "Gehen", "Ist (Std.)", "Soll (Std.)", "Saldo (Std.)", "Bemerkung"])
        for c in w[1]:
            c.font = Font(bold=True)
        for t in d["tage"]:
            w.append([t["datum"], WOCHENTAGE[t["datum"].weekday()], t["kommen"].strftime("%H:%M") if t["kommen"] else "",
                      t["gehen"].strftime("%H:%M") if t["gehen"] else "", round(t["ist"], 2), round(t["soll"], 2),
                      round(t["saldo"], 2), t["grund"] or ""])
            w.cell(row=w.max_row, column=1).number_format = "DD.MM.YYYY"
        n = w.max_row
        w.append(["Summe", "", "", "", f"=SUM(E2:E{n})", f"=SUM(F2:F{n})", f"=SUM(G2:G{n})"])
        for c in w[w.max_row]:
            c.font = Font(bold=True)
        for col, br in zip("ABCDEFGH", (12, 6, 9, 9, 11, 11, 12, 20)):
            w.column_dimensions[col].width = br
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"zeiten_{von:%Y%m%d}_{bis:%Y%m%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def arbeitszeit_aendern(mid, alt, neu, ab):
    """Neue Tagesarbeitszeit ab Datum speichern; vergangene Tage behalten ihren alten Wert."""
    if not q("SELECT id FROM arbeitszeit_verlauf WHERE mitarbeiter_id=%s LIMIT 1", (mid,)):
        x("INSERT INTO arbeitszeit_verlauf (mitarbeiter_id, ab, soll) VALUES (%s,'2000-01-01',%s)", (mid, alt))
    x("DELETE FROM arbeitszeit_verlauf WHERE mitarbeiter_id=%s AND ab>=%s AND ab>'2000-01-01'", (mid, ab))
    x("INSERT INTO arbeitszeit_verlauf (mitarbeiter_id, ab, soll) VALUES (%s,%s,%s)", (mid, ab, neu))
    x("UPDATE mitarbeiter SET soll_stunden_tag=%s WHERE id=%s", (soll_fuer(soll_verlauf(mid), neu, date.today()), mid))


# ---------- Verwaltung (Admin; Ausbilder nur für Mitarbeiter) – bewusst OHNE Passwort-Funktionen ----------
@app.get("/admin")
@nur("ausbilder", "admin")
def admin():
    plaene = {r["gruppe"]: r["inhalt"] for r in q("SELECT gruppe, inhalt FROM stundenplan")}
    for r in q("SELECT DISTINCT gruppe FROM mitarbeiter WHERE gruppe IS NOT NULL AND gruppe<>''"):
        plaene.setdefault(r["gruppe"], "")
    liste = q("SELECT * FROM mitarbeiter ORDER BY aktiv DESC, name")
    if g.ich["rolle"] != "admin":
        liste = [m for m in liste if m["rolle"] == "ma"]
    verlauf = {m["id"]: soll_verlauf(m["id"]) for m in liste}
    return render_template("admin.html", liste=liste, verlauf=verlauf, heute=date.today(),
                           soll_auswahl=SOLL_AUSWAHL, rollen=ROLLEN, plaene=sorted(plaene.items()),
                           schultage={gr: schulzeiten(schultage_laden(), gr) for gr in plaene}, wochentage=WOCHENTAGE)


@app.post("/admin/ma")
@nur("ausbilder", "admin")
def admin_ma():
    f, ich = request.form, g.ich
    try:
        name, login = f["name"].strip(), f["login"].strip().lower()
        soll = float(f["soll"])
        soll_ab = date.fromisoformat(f.get("soll_ab") or date.today().isoformat())
    except (KeyError, ValueError):
        abort(400)
    rolle = f.get("rolle", "ma") if ich["rolle"] == "admin" else "ma"   # Ausbilder legen nur Mitarbeiter an
    if not name or not login or rolle not in ROLLEN or soll not in SOLL_AUSWAHL:
        abort(400)
    aktiv = int("aktiv" in f)
    werte = (name, login, f.get("rfid_uid", "").strip() or None, rolle, f.get("ausbilder", "").strip() or None,
             f.get("gruppe", "").strip() or None, soll, aktiv)
    try:
        if f.get("id", "").isdigit():
            i = int(f["id"])
            alt = q("SELECT rolle, soll_stunden_tag FROM mitarbeiter WHERE id=%s", (i,), True)
            if not alt:
                abort(404)
            if ich["rolle"] != "admin" and alt["rolle"] != "ma":
                abort(403)
            if i == ich["id"] and (rolle != "admin" or not aktiv):
                flash("Den eigenen Admin-Zugang kannst du nicht herabstufen oder deaktivieren.")
                return _zurueck()
            alt_soll = float(alt["soll_stunden_tag"])
            x("UPDATE mitarbeiter SET name=%s, login=%s, rfid_uid=%s, rolle=%s, ausbilder=%s, gruppe=%s, "
              "soll_stunden_tag=%s, aktiv=%s WHERE id=%s", werte + (i,))
            if soll != alt_soll:
                arbeitszeit_aendern(i, alt_soll, soll, soll_ab)
                flash(f"{name} gespeichert. Neue Arbeitszeit bis {feierabend(soll)} Uhr gilt ab {soll_ab:%d.%m.%Y}.")
            else:
                flash(f"{name} gespeichert.")
        else:
            std = q("SELECT wert FROM einstellungen WHERE schluessel='standard_pw_hash'", one=True)
            if not std:
                flash("Standardpasswort fehlt – bitte zuerst init_passwords.py ausführen.")
                return _zurueck()
            x("INSERT INTO mitarbeiter (name, login, rfid_uid, rolle, ausbilder, gruppe, soll_stunden_tag, aktiv, "
              "pw_hash, muss_pw_aendern) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,1)", werte + (std["wert"],))
            flash(f"{name} angelegt (Standardpasswort, Änderung beim ersten Login).")
    except pymysql.err.IntegrityError:
        flash("Login oder UID ist schon vergeben.")
    return _zurueck()


# ---------- Stempel-API für den ESP32 ----------
@app.post("/api/stempeln")
def stempeln():
    if not aus_lokalem_netz():   # ohne Anmeldung: Stempeln nur vom Terminal im Firmennetz, nie aus dem Internet
        return jsonify(fehler="nur im lokalen Netz"), 403
    uid = str((request.get_json(silent=True) or {}).get("uid", "")).strip()
    m = q("SELECT id, name FROM mitarbeiter WHERE rfid_uid=%s AND aktiv=1", (uid,), True)
    if not m:
        return jsonify(fehler="unbekannte Karte"), 404
    auto_ausstempeln()
    jetzt = datetime.now()
    offen = q("SELECT id FROM arbeitszeiten WHERE mitarbeiter_id=%s AND gehen IS NULL", (m["id"],), True)
    if offen:
        x("UPDATE arbeitszeiten SET gehen=%s WHERE id=%s", (jetzt, offen["id"]))
        return jsonify(name=m["name"], aktion="gehen")
    if jetzt >= ende(jetzt.date()):
        return jsonify(name=m["name"], aktion="gesperrt", hinweis="Nach Feierabend wird nicht mehr gezählt")
    x("INSERT INTO arbeitszeiten (mitarbeiter_id, kommen) VALUES (%s,%s)", (m["id"], jetzt))
    return jsonify(name=m["name"], aktion="kommen")
