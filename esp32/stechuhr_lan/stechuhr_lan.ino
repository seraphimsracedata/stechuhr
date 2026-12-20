#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <SPI.h>
#include <MFRC522.h>
#include <Ethernet.h>
#include <EthernetUdp.h>

// =====================================================
// OLED
// =====================================================

#define OLED_ADDR 0x3C
#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64

Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, -1);


// =====================================================
// RC522
// =====================================================

#define SS_PIN 5
#define RST_PIN 27

MFRC522 rfid(SS_PIN, RST_PIN);


// =====================================================
// BUZZER
// =====================================================

#define BUZZER 14


// =====================================================
// LEDs
// =====================================================

#define LED_ROT 33
#define LED_GRUEN 32


// =====================================================
// W5500 ETHERNET
// =====================================================

#define ETH_CS 15

byte mac[] = {
  0xDE,
  0xAD,
  0xBE,
  0xEF,
  0xFE,
  0xED
};

// Beispielwerte – an das eigene Netz anpassen (feste IP des Terminals, Gateway)
IPAddress ip(192, 168, 1, 69);
IPAddress gateway(192, 168, 1, 1);
IPAddress subnet(255, 255, 255, 0);


// =====================================================
// NTP
// =====================================================

EthernetUDP udp;

const unsigned int localPort = 8888;

IPAddress ntpServer(162, 159, 200, 1);

byte packetBuffer[48];


// =====================================================
// ZEIT
// =====================================================

unsigned long ntpEpoch = 0;
unsigned long ntpMillis = 0;


// =====================================================
// PERSONEN / UID-ZUORDNUNG
// =====================================================

// Karten-UID (wie im seriellen Monitor angezeigt) und Anzeigename eintragen,
// z. B. String uid1 = "a1:b2:c3:d4";  String name1 = "M.Muster";
String uid1 = "00:00:00:00";
String name1 = "Mitarbeiter 1";

String uid2 = "00:00:00:00";
String name2 = "Mitarbeiter 2";

String uid3 = "00:00:00:00";
String name3 = "Mitarbeiter 3";

String uid4 = "00:00:00:00";
String name4 = "Mitarbeiter 4";

String uid5 = "00:00:00:00";
String name5 = "Mitarbeiter 5";

String uid6 = "00:00:00:00";
String name6 = "Mitarbeiter 6";

String uid7 = "00:00:00:00";
String name7 = "Mitarbeiter 7";

String uid8 = "00:00:00:00";
String name8 = "Mitarbeiter 8";

String uid9 = "00:00:00:00";
String name9 = "Mitarbeiter 9";

String uid10 = "00:00:00:00";
String name10 = "Mitarbeiter 10";

String uid11 = "00:00:00:00";
String name11 = "Mitarbeiter 11";

String uid12 = "00:00:00:00";
String name12 = "Mitarbeiter 12";

String uid13 = "00:00:00:00";
String name13 = "Mitarbeiter 13";

String uid14 = "00:00:00:00";
String name14 = "Mitarbeiter 14";

String uid15 = "00:00:00:00";
String name15 = "Mitarbeiter 15";

String uid16 = "00:00:00:00";
String name16 = "Mitarbeiter 16";

String uid17 = "00:00:00:00";
String name17 = "Mitarbeiter 17";

String uid18 = "00:00:00:00";
String name18 = "Mitarbeiter 18";

String uid19 = "00:00:00:00";
String name19 = "Mitarbeiter 19";

String uid20 = "00:00:00:00";
String name20 = "Mitarbeiter 20";

String uid21 = "00:00:00:00";
String name21 = "Mitarbeiter 21";

String uid22 = "00:00:00:00";
String name22 = "Mitarbeiter 22";

String uid23 = "00:00:00:00";
String name23 = "Mitarbeiter 23";

String uid24 = "00:00:00:00";
String name24 = "Mitarbeiter 24";


// =====================================================
// MITARBEITER-STATUS
// =====================================================

// false = nicht eingestempelt
// true  = eingestempelt

bool eingestempelt[24] = {};


// =====================================================
// KOMMEN-ZEITEN
// =====================================================

// Hier wird für jeden Mitarbeiter gespeichert,
// wann er zuletzt gekommen ist.

unsigned long kommenZeit[24] = {};


// =====================================================
// NAMEN ANHAND DER UID SUCHEN
// =====================================================

String getName(String uid) {

  if (uid.equalsIgnoreCase(uid1)) return name1;
  if (uid.equalsIgnoreCase(uid2)) return name2;
  if (uid.equalsIgnoreCase(uid3)) return name3;
  if (uid.equalsIgnoreCase(uid4)) return name4;

  if (uid.equalsIgnoreCase(uid5)) return name5;
  if (uid.equalsIgnoreCase(uid6)) return name6;
  if (uid.equalsIgnoreCase(uid7)) return name7;
  if (uid.equalsIgnoreCase(uid8)) return name8;
  if (uid.equalsIgnoreCase(uid9)) return name9;
  if (uid.equalsIgnoreCase(uid10)) return name10;

  if (uid.equalsIgnoreCase(uid11)) return name11;
  if (uid.equalsIgnoreCase(uid12)) return name12;
  if (uid.equalsIgnoreCase(uid13)) return name13;
  if (uid.equalsIgnoreCase(uid14)) return name14;
  if (uid.equalsIgnoreCase(uid15)) return name15;

  if (uid.equalsIgnoreCase(uid16)) return name16;
  if (uid.equalsIgnoreCase(uid17)) return name17;
  if (uid.equalsIgnoreCase(uid18)) return name18;
  if (uid.equalsIgnoreCase(uid19)) return name19;
  if (uid.equalsIgnoreCase(uid20)) return name20;

  if (uid.equalsIgnoreCase(uid21)) return name21;
  if (uid.equalsIgnoreCase(uid22)) return name22;
  if (uid.equalsIgnoreCase(uid23)) return name23;
  if (uid.equalsIgnoreCase(uid24)) return name24;

  return "";
}


// =====================================================
// MITARBEITER-NUMMER ANHAND DER UID
// =====================================================

int getEmployeeIndex(String uid) {

  if (uid.equalsIgnoreCase(uid1)) return 0;
  if (uid.equalsIgnoreCase(uid2)) return 1;
  if (uid.equalsIgnoreCase(uid3)) return 2;
  if (uid.equalsIgnoreCase(uid4)) return 3;

  if (uid.equalsIgnoreCase(uid5)) return 4;
  if (uid.equalsIgnoreCase(uid6)) return 5;
  if (uid.equalsIgnoreCase(uid7)) return 6;
  if (uid.equalsIgnoreCase(uid8)) return 7;
  if (uid.equalsIgnoreCase(uid9)) return 8;
  if (uid.equalsIgnoreCase(uid10)) return 9;

  if (uid.equalsIgnoreCase(uid11)) return 10;
  if (uid.equalsIgnoreCase(uid12)) return 11;
  if (uid.equalsIgnoreCase(uid13)) return 12;
  if (uid.equalsIgnoreCase(uid14)) return 13;
  if (uid.equalsIgnoreCase(uid15)) return 14;

  if (uid.equalsIgnoreCase(uid16)) return 15;
  if (uid.equalsIgnoreCase(uid17)) return 16;
  if (uid.equalsIgnoreCase(uid18)) return 17;
  if (uid.equalsIgnoreCase(uid19)) return 18;
  if (uid.equalsIgnoreCase(uid20)) return 19;

  if (uid.equalsIgnoreCase(uid21)) return 20;
  if (uid.equalsIgnoreCase(uid22)) return 21;
  if (uid.equalsIgnoreCase(uid23)) return 22;
  if (uid.equalsIgnoreCase(uid24)) return 23;

  return -1;
}


// =====================================================
// NTP-PAKET SENDEN
// =====================================================

void sendNTPpacket(IPAddress& address) {

  memset(packetBuffer, 0, 48);

  packetBuffer[0] = 0b11100011;
  packetBuffer[1] = 0;
  packetBuffer[2] = 6;
  packetBuffer[3] = 0xEC;

  udp.beginPacket(address, 123);
  udp.write(packetBuffer, 48);
  udp.endPacket();

  Serial.println("NTP-Anfrage gesendet.");
}


// =====================================================
// NTP ZEIT HOLEN
// =====================================================

bool getNTPTime() {

  sendNTPpacket(ntpServer);

  unsigned long start = millis();

  int packetSize = 0;

  while (millis() - start < 3000) {

    packetSize = udp.parsePacket();

    if (packetSize >= 48) {
      break;
    }

    delay(10);
  }


  if (packetSize < 48) {

    Serial.println("Keine NTP-Antwort erhalten!");

    return false;
  }


  Serial.println("NTP-Antwort erhalten!");

  udp.read(packetBuffer, 48);


  unsigned long highWord =
    word(packetBuffer[40], packetBuffer[41]);

  unsigned long lowWord =
    word(packetBuffer[42], packetBuffer[43]);

  unsigned long secsSince1900 =
    (highWord << 16) | lowWord;


  const unsigned long seventyYears = 2208988800UL;

  unsigned long epoch =
    secsSince1900 - seventyYears;


  // Deutschland: UTC + 2
  epoch += 7200;


  ntpEpoch = epoch;
  ntpMillis = millis();


  Serial.print("NTP Unix-Zeit: ");
  Serial.println(ntpEpoch);


  return true;
}


// =====================================================
// AKTUELLE ZEIT
// =====================================================

unsigned long getCurrentTime() {

  if (ntpEpoch == 0) {
    return 0;
  }

  unsigned long vergangen =
    (millis() - ntpMillis) / 1000;

  return ntpEpoch + vergangen;
}


// =====================================================
// UHRZEIT HH:MM
// =====================================================

String getTimeString() {

  unsigned long currentTime =
    getCurrentTime();

  if (currentTime == 0) {
    return "--:--";
  }


  unsigned long secondsToday =
    currentTime % 86400;


  int hours =
    secondsToday / 3600;

  int minutes =
    (secondsToday % 3600) / 60;


  String result = "";


  if (hours < 10) {
    result += "0";
  }

  result += String(hours);
  result += ":";


  if (minutes < 10) {
    result += "0";
  }

  result += String(minutes);


  return result;
}


// =====================================================
// DAUER ALS HH:MM
// =====================================================

String getDurationString(unsigned long seconds) {

  unsigned long hours =
    seconds / 3600;

  unsigned long minutes =
    (seconds % 3600) / 60;


  String result = "";


  if (hours < 10) {
    result += "0";
  }

  result += String(hours);
  result += ":";


  if (minutes < 10) {
    result += "0";
  }

  result += String(minutes);


  return result;
}


// =====================================================
// STARTBILDSCHIRM
// =====================================================

void showHome() {

  display.clearDisplay();

  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1);


  display.setCursor(0, 0);
  display.println("STECHUHR: bereit!");


  display.setCursor(0, 20);
  display.println("CHIP auflegen!");


  display.setCursor(0, 35);
  display.println("NFC: wartet...");


  display.setCursor(0, 52);
  display.println(getTimeString());


  display.display();
}


// =====================================================
// SETUP
// =====================================================

void setup() {

  Serial.begin(115200);

  delay(1000);


  // ===================================================
  // BUZZER
  // ===================================================

  pinMode(BUZZER, OUTPUT);
  digitalWrite(BUZZER, LOW);


  // ===================================================
  // LEDs
  // ===================================================

  pinMode(LED_ROT, OUTPUT);
  pinMode(LED_GRUEN, OUTPUT);

  digitalWrite(LED_ROT, LOW);
  digitalWrite(LED_GRUEN, LOW);


  // ===================================================
  // OLED
  // ===================================================

  Wire.begin(21, 22);


  if (!display.begin(
        SSD1306_SWITCHCAPVCC,
        OLED_ADDR)) {

    Serial.println("OLED nicht gefunden!");

  } else {

    Serial.println("OLED gefunden!");
  }


  // ===================================================
  // RC522
  // ===================================================

  SPI.begin(18, 19, 23, SS_PIN);

  rfid.PCD_Init();

  Serial.println("RC522 gestartet.");


  // ===================================================
  // ETHERNET
  // ===================================================

  Ethernet.init(ETH_CS);

  Serial.println("Starte Ethernet...");


  Ethernet.begin(
    mac,
    ip,
    gateway,
    gateway,
    subnet
  );


  delay(1000);


  Serial.print("Ethernet IP: ");
  Serial.println(Ethernet.localIP());


  // ===================================================
  // UDP
  // ===================================================

  Serial.println("Starte UDP...");

  udp.begin(localPort);

  Serial.print("UDP Port: ");
  Serial.println(localPort);


  // ===================================================
  // NTP
  // ===================================================

  Serial.println("Synchronisiere Uhrzeit...");


  if (getNTPTime()) {

    Serial.println("Uhrzeit erfolgreich synchronisiert!");

    Serial.print("Aktuelle Zeit: ");
    Serial.println(getTimeString());

  } else {

    Serial.println(
      "Uhrzeit konnte nicht synchronisiert werden!"
    );
  }


  // ===================================================
  // STARTBILDSCHIRM
  // ===================================================

  showHome();


  Serial.println();
  Serial.println("================================");
  Serial.println("STECHUHR BEREIT");
  Serial.println("================================");
}


// =====================================================
// LOOP
// =====================================================

void loop() {


  // ===================================================
  // NFC KARTE PRÜFEN
  // ===================================================

  if (!rfid.PICC_IsNewCardPresent()) {
    return;
  }


  if (!rfid.PICC_ReadCardSerial()) {
    return;
  }


  // ===================================================
  // UID AUSLESEN
  // ===================================================

  String uid = "";


  Serial.println();
  Serial.println("NFC-Karte erkannt!");

  Serial.print("UID: ");


  for (byte i = 0; i < rfid.uid.size; i++) {

    if (rfid.uid.uidByte[i] < 0x10) {

      Serial.print("0");

      uid += "0";
    }


    Serial.print(
      rfid.uid.uidByte[i],
      HEX
    );


    uid += String(
      rfid.uid.uidByte[i],
      HEX
    );


    if (i < rfid.uid.size - 1) {

      Serial.print(":");

      uid += ":";
    }
  }


  Serial.println();

  Serial.print("Gelesene UID: ");
  Serial.println(uid);


  // ===================================================
  // AKTUELLE ZEIT
  // ===================================================

  unsigned long currentTime =
    getCurrentTime();

  String timeString =
    getTimeString();


  Serial.print("Uhrzeit: ");
  Serial.println(timeString);


  // ===================================================
  // PERSON SUCHEN
  // ===================================================

  String name =
    getName(uid);

  int employeeIndex =
    getEmployeeIndex(uid);


  // ===================================================
  // KARTE NICHT ERLAUBT
  // ===================================================

  if (name == "" || employeeIndex == -1) {

    Serial.println("KARTE NICHT ERLAUBT!");
    Serial.println("Unbekannte UID");


    // ---------- ROTE LED ----------

    digitalWrite(LED_GRUEN, LOW);
    digitalWrite(LED_ROT, HIGH);


    // ---------- BUZZER ----------

    tone(BUZZER, 1000);

    delay(1000);

    noTone(BUZZER);


    // ---------- OLED ----------

    display.clearDisplay();

    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);


    display.setCursor(0, 0);
    display.println("KARTE ABGELEHNT!");


    display.setCursor(0, 20);
    display.println("UNBEKANNTE KARTE");


    display.setCursor(0, 40);
    display.println(uid);


    display.setCursor(0, 55);
    display.println(timeString);


    display.display();


    // ---------- KARTE BEENDEN ----------

    delay(3000);

    digitalWrite(LED_ROT, LOW);
    digitalWrite(LED_GRUEN, LOW);

    rfid.PICC_HaltA();
    rfid.PCD_StopCrypto1();

    showHome();

    return;
  }


  // ===================================================
  // KARTE ERLAUBT
  // ===================================================

  Serial.println("KARTE ERLAUBT!");

  Serial.print("Person: ");
  Serial.println(name);


  // ===================================================
  // NOCH NICHT EINGESTEMPELT
  // ===================================================

  if (!eingestempelt[employeeIndex]) {

    // -------------------------------------------------
    // KOMMEN
    // -------------------------------------------------

    eingestempelt[employeeIndex] = true;

    kommenZeit[employeeIndex] = currentTime;


    Serial.println();
    Serial.println("==============================");
    Serial.println("KOMMEN");
    Serial.print("Person: ");
    Serial.println(name);
    Serial.print("Zeit: ");
    Serial.println(timeString);
    Serial.println("==============================");


    // ---------- GRÜNE LED ----------

    digitalWrite(LED_ROT, LOW);
    digitalWrite(LED_GRUEN, HIGH);


    // ---------- BUZZER ----------

    tone(BUZZER, 1500);

    delay(100);

    noTone(BUZZER);

    delay(100);

    tone(BUZZER, 1500);

    delay(100);

    noTone(BUZZER);


    // ---------- OLED ----------

    display.clearDisplay();

    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);


    display.setCursor(0, 0);
    display.println("KOMMEN");


    display.setCursor(0, 18);
    display.println(name);


    display.setCursor(0, 38);
    display.println("Arbeitsbeginn:");


    display.setCursor(0, 52);
    display.println(timeString);


    display.display();
  }


  // ===================================================
  // BEREITS EINGESTEMPELT
  // ===================================================

  else {

    // -------------------------------------------------
    // GEHEN
    // -------------------------------------------------

    unsigned long gehenZeit =
      currentTime;


    unsigned long arbeitszeit =
      gehenZeit - kommenZeit[employeeIndex];


    eingestempelt[employeeIndex] = false;


    Serial.println();
    Serial.println("==============================");
    Serial.println("GEHEN");
    Serial.print("Person: ");
    Serial.println(name);

    Serial.print("Arbeitsbeginn: ");

    // Arbeitsbeginn als Uhrzeit berechnen
    unsigned long startSecondsToday =
      kommenZeit[employeeIndex] % 86400;

    int startHours =
      startSecondsToday / 3600;

    int startMinutes =
      (startSecondsToday % 3600) / 60;

    if (startHours < 10) Serial.print("0");
    Serial.print(startHours);
    Serial.print(":");

    if (startMinutes < 10) Serial.print("0");
    Serial.println(startMinutes);


    Serial.print("Arbeitsende: ");
    Serial.println(timeString);


    Serial.print("Arbeitszeit: ");
    Serial.println(
      getDurationString(arbeitszeit)
    );

    Serial.println("==============================");


    // ---------- GRÜNE LED ----------

    digitalWrite(LED_ROT, LOW);
    digitalWrite(LED_GRUEN, HIGH);


    // ---------- BUZZER ----------

    tone(BUZZER, 1500);

    delay(100);

    noTone(BUZZER);

    delay(100);

    tone(BUZZER, 1500);

    delay(100);

    noTone(BUZZER);


    // ---------- ARBEITSZEIT BERECHNEN ----------

    String arbeitszeitString =
      getDurationString(arbeitszeit);


    // ---------- OLED ----------

    display.clearDisplay();

    display.setTextColor(SSD1306_WHITE);
    display.setTextSize(1);


    display.setCursor(0, 0);
    display.println("GEHEN");


    display.setCursor(0, 15);
    display.println(name);


    display.setCursor(0, 30);
    display.print("Bis: ");
    display.println(timeString);


    display.setCursor(0, 45);
    display.print("Arbeitszeit:");


    display.setCursor(75, 45);
    display.println(arbeitszeitString);


    display.display();
  }


  // ===================================================
  // KARTE BEENDEN
  // ===================================================

  delay(3000);


  digitalWrite(LED_ROT, LOW);
  digitalWrite(LED_GRUEN, LOW);


  rfid.PICC_HaltA();

  rfid.PCD_StopCrypto1();


  // ===================================================
  // STARTBILDSCHIRM
  // ===================================================

  showHome();
}