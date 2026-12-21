# FP2 Firmware: Machbarkeitsprüfung ohne Entwicklerkonto

**Forschungsbranch, keine neue HACS-Version.** Die bestehende Integration auf main ist unverändert. Kein Schreibzugriff auf das Gerät wird durch diese Prüfwerkzeuge ausgeführt.

## 1. Lokal (bevorzugt)

Der PS-S02E besitzt laut veröffentlichten HomeKit-Zubehörbeschreibungen einen herstellerspezifischen Firmware-Service. Er enthält eine Firmware-Version, Status sowie schreibbare URL-/Checksumme-Characteristics. Es fehlen aber ein verifizierter Update-Ablauf, ein belastbarer Nachweis des erforderlichen Prüfsummenformats sowie ein Nachweis für das separate Radar-Firmware-Update. Insbesondere kann HomeKit nur einen verkürzten Firmwarestand ausweisen.

- [FP2 HomeKit Service](https://github.com/ebaauw/fp2-proxy/wiki/Aqara-FP2)
- [PS-S02E Zubehörbeschreibung](https://github.com/Apollon77/ioBroker.homekit-controller/issues/337)
- [FP2 Firmware und Radar-Modul](https://homeautomated.net/investigations/aqara-fp2-support-case)

**Keine URL/Checksumme schreiben**, bis Protokoll und passendes Firmware-Paket nachweisbar sind. Das Vorhandensein der Characteristics ist kein Beweis, dass das Firmware-Update funktioniert.

### Prüfen am eigenen FP2

1. Home Assistant → Einstellungen → Geräte & Dienste → Gerät FP2 → **Diagnosedaten herunterladen**.
2. [tools/homekit_probe.py](../tools/homekit_probe.py) herunterladen (Raw/Download auf GitHub).
3. Python 3 (keine Bibliotheken nötig) in einem Terminal starten:

   Windows: `py -3 homekit_probe.py "diagnostics.json"`

   Linux/macOS: `python3 homekit_probe.py "diagnostics.json"`

   Den richtigen lokalen Dateinamen/Pfad verwenden.
4. Die erzeugte JSON-Ausgabe weitergeben. Der Filter gibt nur bekannte Firmware-UUIDs, die Rechte und ausgewählte Werte aus; keine Pairing-Schlüssel, Seriennummern, URLs, Prüfsummen, Raumnamen oder übrige Diagnosedaten. Kein Netzverkehr. Die komplette Diagnosedatei bitte nicht veröffentlichen.

Wenn kein Service im Export gefunden wird, bedeutet das nur, dass er in diesem Export nicht enthalten ist, nicht zwingend dass das Gerät ihn nicht hat.

### Lokaler Gerätebefund (PS-S02E, Home Assistant 2026.12.3)

Ein gefilterter HomeKit-Diagnoseexport eines FP2 mit Firmware 1.3.6 bestätigt den bekannten Dienst auf IID 80. Das Modell meldet `lumi.motion.agl001`. Status (IID 81) ist lesbar/ereignisfähig und liefert -1; die URL (IID 82) und Prüfsumme (IID 83) sind als schreibbare Strings ausgewiesen. Firmware-Version (IID 85) ist lesbar. Diese Angaben belegen die Schnittstelle, aber nicht einen erfolgreichen Schreibzugriff oder die Bedeutung des Statuscodes. Die Geräteidentität und alle Pairing-Daten wurden ausgeschlossen.

Das [Community-Firmware-Archiv](https://github.com/absent42/Aqara-Firmware-Archive/blob/main/REGIONS.md) nennt für das Modell die Hauptfirmware 1.3.6_0003. [Aqara Firmware Query](https://github.com/absent42/Aqara-Firmware-Query) dokumentiert einen getrennten Radar-Firmware-Typ. Der HomeKit-Wert 1.3.6 reicht daher nicht aus, um die Verfügbarkeit einer geeigneten neueren Firmware zu beurteilen. Für die nächste Prüfung sind vollständige Versionsnummer und ggf. das konkrete Updateangebot der Aqara-App erforderlich.

## 2. Optionale Cloud-Alternative mit normalem Aqara-Konto

Laut [offizieller Aqara-MCP-Dokumentation](https://github.com/aqara/aqara-mcp-server) kann ein Nutzer nach Anmeldung auf [agent.aqara.com/login](https://agent.aqara.com/login) ohne eigene Entwickler-App einen Agent-API-Key erhalten. Die zwei dokumentierten Firmware-Tools sind `device_firmware_inquiry` und `device_firmware_upgrade`. Letzteres wird absichtlich nicht aufgerufen. Die reale Verfügbarkeit für FP2 und die exakten Antworten sind noch unbestätigt.

1. Nur falls die optionale Cloud-Abfrage gewünscht ist, normal bei Aqara anmelden und den Agent-API-Key kopieren. Keine Zugangsdaten oder Schlüssel im Chat/GitHub posten.
2. [tools/aqara_mcp_probe.py](../tools/aqara_mcp_probe.py) herunterladen.
3. Im Terminal `py -3 aqara_mcp_probe.py` (Windows) bzw. `python3 aqara_mcp_probe.py` (Linux/macOS) ausführen.
4. API-Key im verdeckten Eingabefeld und die exakte Geräte-ID aus Aqara Home eingeben. Die einzige URL ist der offizielle HTTPS-MCP-Endpunkt, es werden keine Weiterleitungen gefolgt. Die Abfrage ist auf genau eine ID beschränkt und die Software kann keine Firmware installieren.
5. Die Ausgabe prüfen und ausschließlich die anonymisierte Abfrage teilen. Falls ein Server-Antworttext nicht als JSON vorliegt, kann optional `--show-local-result` die private Antwort lokal anzeigen; diese bitte nicht ungeprüft weitergeben.

## Freigabekriterien

- Lokalen Weg nur bei dokumentiertem und erfolgreich reproduziertem Update-Verfahren (inklusive exakter Hardware-/Firmware-Variante und Radar-Komponente).
- Alternativen Agent-Weg erst nach realer Abfrage: Gerät eindeutig erkannt, tatsächliches Updateangebot erhältlich, genauer Rückgabetyp und sicher begrenzter Installationsaufruf. Ein späterer Test muss die installierte Version vor/nach dem Update und die Funktion des Gerätes belegen.
- Keine HACS-Update-Entität mit Install-Funktion, bis der jeweilige Weg plausibel verifiziert wurde.

## Tests

`python3 -m unittest discover -s tests -p test_probes.py -v`

Tests arbeiten offline mit synthetischen Antworten; sie prüfen insbesondere, dass kein Schreibaufruf gesendet wird und dass sensible Daten des HomeKit-Exports nicht im Ergebnis erscheinen. Sie simulieren keine erfolgreiche physische Firmware-Installation.
