# Aqara FP2 Firmware — v0.2.2 (experimental)

HACS custom integration for **Aqara Presence Sensor FP2**, local via the existing HomeKit Device pairing. No Aqara developer credentials or account required for new local entries.

> **Experimental installer: hardware test pending.** Local characteristics were read in an FP2 PS-S02E diagnostic export; their vendor-specific OTA write sequence and actual flashing behavior have not been verified. This is not a proven installer or a vendor-supported upgrade route. A wrong firmware or interrupted upgrade can brick your sensor. Never use an existing working sensor to repeatedly test unknown writes.

## Installation über HACS

1. HACS / Marketplace → benutzerdefinierte Repositories → `https://github.com/mksp1996/aqara-fp2-firmware` (Integration).
2. Herunterladen (v0.2.2 / Standardbranch), Home Assistant neu starten.
3. Der FP2 muss bereits über **HomeKit Device** in Home Assistant verbunden sein (IP). Geräte & Dienste → Integration hinzufügen → Aqara FP2 Firmware. Den erkannten FP2 auswählen. Weitere FP2 können separat hinzugefügt werden.
4. EU oder die passende Firmware-Region wählen. Der Archivabgleich ist optional (öffentliche GitHub-Daten, kein Aqara-Konto). Kein erneutes Pairing.
5. Vorbestehende Cloud-Einträge aus v0.1.0 bleiben kompatibel, verwenden aber weiterhin die bisherigen Aqara-Zugangsdaten. Entferne den alten **Aqara FP2 Firmware**-Eintrag (nicht HomeKit Device) und füge ihn für lokalen Betrieb erneut hinzu. Neue Einträge benötigen keine Zugangsdaten.

Minimum Home Assistant: 2026.12.0; the internal HomeKit adapter was checked against HA 2026.12.3 source. Changes to HA's private HomeKit interfaces may break compatibility.

## Lokale Überwachung

- Die Integration nutzt die bestehende HomeKit-Paarung, liest Modell, Hardware-Version, Hauptfirmware und den **rohen** OTA-Status direkt am Gerät.
- Das öffentliche [Aqara Firmware Archive](https://github.com/absent42/Aqara-Firmware-Archive/tree/main/Presence%20Sensor%20FP2) wird optional stündlich nach der regionalen Hauptfirmware abgefragt. Es ist ein Community-Archiv und kein Nachweis eines gerätespezifischen Aqara-Rollouts.
- HomeKit meldet z. B. `1.3.6`, nicht die vollständige Build-/Radar-Version `1.3.6_0003.0100`. Bei gleichem Hauptversions-Präfix wird **kein** Update angeboten, da die vollständige Version unbekannt ist. Seit v0.2.2 zeigen separate Diagnosesensoren die live gelesene Hauptfirmware, die regionale Archivversion und den Prüfstatus. Radar-OTA wird nicht unterstützt.
- Die Update-Entität **Hauptfirmware (Archivabgleich)** vergleicht nur die Hauptversions-Präfixe (z. B. 1.3.6), nicht Build oder Radar. Bei gleichem oder älterem Archiv-Präfix meldet sie kein neues Hauptversions-Update; das ist keine Aussage über den vollständigen Firmwarestand. Bei deaktiviertem oder fehlgeschlagenem Archivabgleich bleibt der Update-Status unbekannt. Die installierte Hauptversion ist unabhängig davon im Diagnosesensor sichtbar.
- Update-Entität ist für die Anzeige. Aus Sicherheitsgründen hat sie **keinen** normalen Installieren-Knopf; die folgende echte experimentelle HAP-Schreibfunktion ist ein eigener, manuell bestätigter Administrator-Aufruf.

## Experimentelle Installation (optional)

Nur bewusst aktivieren, wenn ein **nachweislich neuerer** Hauptversions-Präfix existiert und eine offizielle Datei für genau das Modell sowie die passende Region/HW-Revision verfügbar ist. Derzeit ist der Beispielstand 1.3.6 gleich dem HomeKit-Stand; Installation/Downgrade/Reflash werden abgelehnt.

1. In den Integrationsoptionen den Archivabgleich und **Experimentelle lokale Installation** aktivieren. Nur PS-S02E Hardware 1.0.0 ist für Schreibzugriffe freigegeben.
2. Benötigt werden die exakte neuere Hauptfirmware-Version, deren direkte offizielle `https://cdn.aqara.com/cdn/opencloud-product/...`-Datei-URL (keine Weiterleitungen/Query-Parameter), und eine aus dem FP2-LAN erreichbare private Home-Assistant-IPv4-Basisadresse (z. B. `http://192.168.1.10:8123`). Die Integration erfindet keine Download-URLs und bietet keine fremde Firmware an. Eine Internetverbindung ist zum Herunterladen aus dem öffentlichen Aqara-CDN nötig; **keine Aqara-Kontocloud**.
3. Entwicklerwerkzeuge → Aktionen → `aqara_fp2_firmware.experimental_install`. FP2-Update-Entität, Zielversion, Download-URL, LAN-Adresse und Bestätigungstext `EXPERIMENTAL OTA` eingeben. Nur Administratoren dürfen aufrufen. Nicht automatisieren. Achte auf stabile Stromversorgung und stabiles LAN.
4. HA vergleicht Modell/HW/Region, Dateigröße und MD5 mit öffentlichen Archivmetadaten, lädt die Datei per TLS ohne Weiterleitung und stellt sie über ein zufälliges, 30 Minuten gültiges lokales Download-Token bereit. Der Sensor erhält eine kurze URL (auf deinem Gerät 64 Zeichen maximal), keine Zugangsdaten. Die Datei enthält ausschließlich öffentlich verfügbare Firmware, keine persönlichen Informationen. Der Download-Endpunkt ist temporär ohne HA-Anmeldung über das zufällige Token erreichbar; nutze nur ein vertrauenswürdiges LAN und teile das Token nicht. MD5 dient dem Abgleich, ersetzt aber keine kryptografische Herstellersignatur.
5. Der Schreibversuch sendet Prüfsumme und lokale URL in **einem HomeKit-Request (Checksumme zuerst)**. Das ist eine unbestätigte Hypothese, kein verifiziertes Aqara-Protokoll. Erfolgreich angenommene HAP-Schreibbefehle **beweisen keine Installation**. Rohstatus und Hauptversionsänderung werden ausgelesen; die Statuscodes werden nicht als Prozentwerte interpretiert.
6. Ein Versuch wird vor dem Schreiben gespeichert. Bei Fehler, Timeout, unverändertem Hauptstand oder unverifizierbarem Ergebnis nicht erneut versuchen. Prüfe die Aqara-App und Gerätefunktion; die Integration sperrt erneute Versuche, bis das Ziel-Hauptversions-Präfix live beobachtet wird. Strom und Home Assistant während des Downloads/Updates nicht unterbrechen. Bei unklarer Situation bitte nicht die Sperre durch Löschen der Integration umgehen.

Kein erzwungener Downgrade, keine Installation gleicher Basisversion, keine Radar-OTA, keine Firmware-Dateien im Repo. Es gibt keinen garantierten Wiederherstellungsweg. Die Installationsfunktion ist explizit experimentell; bisherige Tests simulieren nur Protokoll und Sicherheitsprüfungen, keine Hardware-Installation.

## Tests und Quellen

`python3 -m unittest discover -s tests -v` (aiohttp erforderlich). 

- [FP2 HomeKit firmware service](https://github.com/ebaauw/fp2-proxy/wiki/Aqara-FP2)
- [PS-S02E accessory data](https://github.com/Apollon77/ioBroker.homekit-controller/issues/337)
- [Home Assistant HomeKit connection, 2026.12.3](https://github.com/home-assistant/core/blob/2026.12.3/homeassistant/components/homekit_controller/connection.py)
- [Aqara Firmware Archive](https://github.com/absent42/Aqara-Firmware-Archive)
- [Aqara Firmware Query (separate radar entry)](https://github.com/absent42/Aqara-Firmware-Query)

Unofficial community integration. Not affiliated with Aqara or Home Assistant.
