-- Stechuhr v2: Erweiterung der bestehenden Datenbank "stechuhr" (MariaDB 10.11)
-- Ausführen:  sudo mariadb stechuhr < schema.sql
ALTER TABLE mitarbeiter
  ADD COLUMN IF NOT EXISTS login VARCHAR(40) NULL,
  ADD COLUMN IF NOT EXISTS rolle ENUM('ma','ausbilder','admin') NOT NULL DEFAULT 'ma',
  ADD COLUMN IF NOT EXISTS ausbilder VARCHAR(100) NULL,
  ADD COLUMN IF NOT EXISTS gruppe VARCHAR(60) NULL,
  ADD COLUMN IF NOT EXISTS pw_hash VARCHAR(255) NULL,
  ADD COLUMN IF NOT EXISTS muss_pw_aendern TINYINT(1) NOT NULL DEFAULT 1;
ALTER TABLE mitarbeiter ADD UNIQUE INDEX IF NOT EXISTS uq_login (login);
-- Überstundenkonto vom Admin auf 0 gesetzt: gezählt wird erst ab diesem Tag (NULL = ab dem ersten Stempel)
ALTER TABLE mitarbeiter ADD COLUMN IF NOT EXISTS konto_ab DATE NULL;
-- Mitarbeiter ohne Karte erlauben (mehrere NULL-Werte sind trotz UNIQUE-Index erlaubt)
ALTER TABLE mitarbeiter MODIFY rfid_uid VARCHAR(20) NULL;

CREATE TABLE IF NOT EXISTS einstellungen (
  schluessel VARCHAR(40) PRIMARY KEY,
  wert TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS status_log (
  id INT AUTO_INCREMENT PRIMARY KEY,
  mitarbeiter_id INT NOT NULL,
  datum DATE NOT NULL,
  ab_zeit TIME NOT NULL,
  status VARCHAR(20) NOT NULL,
  nachtrag TINYINT(1) NOT NULL DEFAULT 0,
  bestaetigt TINYINT(1) NOT NULL DEFAULT 1,
  erstellt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_ma_datum (mitarbeiter_id, datum)
);
CREATE TABLE IF NOT EXISTS geplante_abwesenheit (
  id INT AUTO_INCREMENT PRIMARY KEY,
  mitarbeiter_id INT NOT NULL,
  art VARCHAR(40) NOT NULL,
  von DATE NOT NULL,
  bis DATE NOT NULL,
  KEY idx_ma (mitarbeiter_id)
);
-- Nachgetragene Arbeitszeiten (nicht gestempelt), warten auf Bestätigung durch Ausbilder/Admin
CREATE TABLE IF NOT EXISTS zeit_nachtrag (
  id INT AUTO_INCREMENT PRIMARY KEY,
  mitarbeiter_id INT NOT NULL,
  kommen DATETIME NOT NULL,
  gehen DATETIME NOT NULL,
  erstellt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_ma (mitarbeiter_id)
);
-- Änderungen der Tagesarbeitszeit (Verkürzung) mit Gültigkeitsdatum, damit alte Tage richtig bleiben
CREATE TABLE IF NOT EXISTS arbeitszeit_verlauf (
  id INT AUTO_INCREMENT PRIMARY KEY,
  mitarbeiter_id INT NOT NULL,
  ab DATE NOT NULL,
  soll DECIMAL(4,2) NOT NULL,
  KEY idx_ma_ab (mitarbeiter_id, ab)
);
CREATE TABLE IF NOT EXISTS stundenplan (
  gruppe VARCHAR(60) PRIMARY KEY,
  inhalt TEXT NOT NULL
);
