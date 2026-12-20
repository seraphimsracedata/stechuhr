// Stechuhr: ESP32 + RC522 -> HTTP-POST an das Flask-Backend
//
// Verkabelung RC522 -> ESP32:
//   SDA (SS) -> GPIO 5
//   SCK      -> GPIO 18
//   MOSI     -> GPIO 23
//   MISO     -> GPIO 19
//   RST      -> GPIO 22
//   3.3V     -> 3V3   (NICHT 5V!)
//   GND      -> GND
//   IRQ      -> nicht angeschlossen

#include <WiFi.h>
#include <HTTPClient.h>
#include <SPI.h>
#include <MFRC522.h>

// ---------- Hier anpassen ----------
const char* WLAN_NAME     = "DEIN_WLAN_NAME";
const char* WLAN_PASSWORT = "DEIN_WLAN_PASSWORT";
const char* SERVER_URL    = "http://SERVER-IP:5000/api/stempeln";
// -----------------------------------

#define SS_PIN  5
#define RST_PIN 22
#define LED_PIN 2   // Onboard-LED der meisten ESP32-DevKits

const unsigned long SPERRZEIT_MS = 5000;  // Karte 5 s lang nicht erneut auswerten

MFRC522 rfid(SS_PIN, RST_PIN);
unsigned long letzteStempelung = 0;

void blinken(int anzahl, int dauerMs) {
  for (int i = 0; i < anzahl; i++) {
    digitalWrite(LED_PIN, HIGH);
    delay(dauerMs);
    digitalWrite(LED_PIN, LOW);
    delay(dauerMs);
  }
}

void wlanVerbinden() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.print("Verbinde mit WLAN");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WLAN_NAME, WLAN_PASSWORT);

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 15000) {
    delay(500);
    Serial.print(".");
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.print(" verbunden, IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println(" fehlgeschlagen");
  }
}

String uidAlsText() {
  String uid = "";
  for (byte i = 0; i < rfid.uid.size; i++) {
    if (rfid.uid.uidByte[i] < 0x10) uid += "0";
    uid += String(rfid.uid.uidByte[i], HEX);
  }
  uid.toUpperCase();
  return uid;
}

void stempeln(const String& uid) {
  wlanVerbinden();
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("Kein WLAN, Stempelung nicht gesendet");
    blinken(5, 100);
    return;
  }

  HTTPClient http;
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "application/json");
  http.setTimeout(5000);

  int code = http.POST("{\"uid\":\"" + uid + "\"}");
  String antwort = http.getString();
  http.end();

  Serial.print("Antwort (");
  Serial.print(code);
  Serial.print("): ");
  Serial.println(antwort);

  if (code == 200) {
    if (antwort.indexOf("kommen") >= 0) {
      blinken(1, 800);      // 1x lang = eingestempelt
    } else {
      blinken(2, 250);      // 2x kurz = ausgestempelt
    }
  } else if (code == 404) {
    blinken(3, 150);        // 3x schnell = Karte unbekannt
  } else {
    blinken(5, 100);        // 5x schnell = Serverfehler / nicht erreichbar
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);

  SPI.begin();       // nutzt beim ESP32 standardmäßig SCK=18, MISO=19, MOSI=23
  rfid.PCD_Init();

  wlanVerbinden();
  Serial.println("Bereit. Karte an den Leser halten.");
}

void loop() {
  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) {
    return;
  }

  String uid = uidAlsText();
  Serial.print("Karte erkannt: ");
  Serial.println(uid);

  // Doppelte Auslösung verhindern, wenn die Karte länger am Leser bleibt
  bool gesperrt = (letzteStempelung != 0) && (millis() - letzteStempelung < SPERRZEIT_MS);
  if (!gesperrt) {
    stempeln(uid);
    letzteStempelung = millis();
  } else {
    Serial.println("Gesperrt (zu kurz nach letzter Stempelung)");
  }

  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
}
