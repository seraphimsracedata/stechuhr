"""Einmalig ausführen (Terminal, auf dem Server):  python init_passwords.py
- speichert den Hash des Standardpassworts (das Klartextpasswort wird nirgends abgelegt)
- vergibt Logins für Mitarbeiter ohne Login und setzt alle ohne Passwort auf das Standardpasswort
- legt den ersten Admin an bzw. befördert einen vorhandenen Login zum Admin
Benötigt die DB-Zugangsdaten als Umgebungsvariablen (DB_USER, DB_PASS, ...)."""
import getpass, os, re
import pymysql
from werkzeug.security import generate_password_hash

c = pymysql.connect(host=os.environ.get("DB_HOST", "localhost"), user=os.environ.get("DB_USER", "stechuhr"),
                    password=os.environ.get("DB_PASS", ""), database=os.environ.get("DB_NAME", "stechuhr"),
                    charset="utf8mb4", autocommit=True)
cur = c.cursor()
pw = getpass.getpass("Standardpasswort (mind. 8 Zeichen): ")
if len(pw) < 8:
    raise SystemExit("Zu kurz.")
h = generate_password_hash(pw)
cur.execute("REPLACE INTO einstellungen (schluessel, wert) VALUES ('standard_pw_hash', %s)", (h,))

def login_aus_name(n):
    n = n.lower().translate(str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}))
    return re.sub(r"[^a-z0-9]+", ".", n).strip(".")[:40]

cur.execute("SELECT id, name FROM mitarbeiter WHERE login IS NULL")
for i, n in cur.fetchall():
    cur.execute("UPDATE mitarbeiter SET login=%s WHERE id=%s", (login_aus_name(n), i))
cur.execute("UPDATE mitarbeiter SET pw_hash=%s, muss_pw_aendern=1 WHERE pw_hash IS NULL", (h,))

admin = input("Login des Admins (vorhanden oder neu): ").strip().lower()
cur.execute("SELECT id FROM mitarbeiter WHERE login=%s", (admin,))
if cur.fetchone():
    cur.execute("UPDATE mitarbeiter SET rolle='admin' WHERE login=%s", (admin,))
else:
    cur.execute("INSERT INTO mitarbeiter (name, login, rolle, soll_stunden_tag, aktiv, pw_hash, muss_pw_aendern) "
                "VALUES (%s, %s, 'admin', 8, 1, %s, 1)", (admin, admin, h))
print("Fertig. Alle Logins:")
cur.execute("SELECT login, rolle FROM mitarbeiter ORDER BY name")
for l, r in cur.fetchall():
    print(f"  {l:30} {r}")
