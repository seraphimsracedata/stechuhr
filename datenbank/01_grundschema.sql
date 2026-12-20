-- Stechuhr: Datenbank-Grundschema (ohne Testdaten)
-- Danach 02_erweiterung_v2.sql ausführen. deploy/install.sh legt einen eigenen DB-Benutzer an,
-- der App-Benutzer unten wird dann nur gebraucht, wenn man ohne install.sh arbeitet.
-- Vor dem Ausführen: HIER_SICHERES_PASSWORT ersetzen.

CREATE DATABASE IF NOT EXISTS stechuhr CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

-- App-Benutzer fürs Backend. Läuft das Backend auf einem ANDEREN Rechner als
-- die Datenbank, statt 'localhost' dessen IP-Adresse eintragen (in beiden Zeilen).
CREATE USER IF NOT EXISTS 'stechuhr_app'@'localhost' IDENTIFIED BY 'HIER_SICHERES_PASSWORT';
GRANT SELECT, INSERT, UPDATE ON stechuhr.* TO 'stechuhr_app'@'localhost';

USE stechuhr;

CREATE TABLE IF NOT EXISTS mitarbeiter (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL,
  rfid_uid VARCHAR(20) NOT NULL UNIQUE,
  soll_stunden_tag DECIMAL(4,2) NOT NULL DEFAULT 8.00,
  aktiv TINYINT(1) NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS arbeitszeiten (
  id INT AUTO_INCREMENT PRIMARY KEY,
  mitarbeiter_id INT NOT NULL,
  kommen DATETIME NOT NULL,
  gehen DATETIME NULL,
  dauer_min INT AS (TIMESTAMPDIFF(MINUTE, kommen, gehen)) STORED,
  FOREIGN KEY (mitarbeiter_id) REFERENCES mitarbeiter(id),
  INDEX (mitarbeiter_id, kommen)
);

CREATE OR REPLACE VIEW tagessaldo AS
SELECT m.id AS mitarbeiter_id,
       m.name,
       DATE(a.kommen) AS tag,
       ROUND(SUM(a.dauer_min) / 60, 2) AS ist_stunden,
       m.soll_stunden_tag AS soll_stunden,
       ROUND(SUM(a.dauer_min) / 60 - m.soll_stunden_tag, 2) AS saldo_stunden
FROM arbeitszeiten a
JOIN mitarbeiter m ON m.id = a.mitarbeiter_id
WHERE a.gehen IS NOT NULL
GROUP BY m.id, m.name, DATE(a.kommen), m.soll_stunden_tag;
