# Aqara FP2 Firmware (HACS) — experimental v0.1.0

Home Assistant custom integration for the Aqara Presence Sensor FP2 (PS-S02E / PS-S02D, cloud model `lumi.motion.agl001`). Adds a native firmware update entity while leaving HomeKit presence zones and automations untouched.

**Status: experimental.** The integration implements the documented Aqara Open API, but the firmware installation has not been tested against physical FP2 hardware. Aqara must grant your developer application access to the relevant firmware endpoints. HomeKit alone is not sufficient. No firmware is included or flashed directly.

## Installation

1. Open HACS → ⋮ → Custom repositories (Benutzerdefinierte Repositories).
2. Add `https://github.com/mksp1996/aqara-fp2-firmware` as **Integration**.
3. Download **Aqara FP2 Firmware** using the default branch and restart Home Assistant (2025.1+).
4. Settings → Devices & services → Add integration → **Aqara FP2 Firmware**.

If using the integrated Marketplace, add the same custom integration repository.

## Einrichtung (DE)

- Den FP2 in Aqara Home mit dem eigenen Konto verbunden lassen. HomeKit muss nicht entfernt werden.
- Unter [Aqara Developer Platform](https://developer.aqara.com/) eine eigene autorisierte Open-API-Anwendung mit App-ID, Key-ID und App-Key erstellen. Die Anwendung benötigt Kontoautorisierung sowie Geräte- und OTA-Rechte. Nicht jedes Entwicklerkonto erhält diese Rechte.
- Die passende Kontoregion auswählen (für ein europäisches Konto meist EU, nicht automatisch aus dem Wohnort abgeleitet).
- Geräte-ID (DID) aus der Aqara-App übernehmen. Für FP2 ist das üblicherweise `lumi1.` plus die zwölf Hex-Ziffern der Seriennummer ohne Trennzeichen. In der Integration die DID exakt eingeben.
- E-Mail oder Telefonnummer des Aqara-Kontos und die Entwickler-App-Zugangsdaten ausschließlich lokal in Home Assistant eingeben; Bestätigungscode eingeben. Das Aqara-Passwort wird nicht abgefragt. Token werden automatisch vor Ablauf erneuert.
- Bei einer exakt passenden Seriennummer im HA-Geräteregister wird die Update-Entität dem vorhandenen Aqara-Gerät zugeordnet; andernfalls entsteht ein separates Gerät.
- Im Bereich Einstellungen → System → Updates bzw. beim Gerät eine verfügbare Firmware auswählen. Installieren nur mit stabiler Stromversorgung und Internetverbindung.

## What the integration really does

- Signs requests to the region-specific official Aqara Open API using your own app credentials.
- Uses `query.device.info` to validate the exact device and model, and read the installed firmware.
- Uses `query.ota.firmware` to show the newest published model firmware (release state 2). **This is a catalogue, not a guarantee of rollout eligibility for your specific sensor.**
- On manual Install, checks the model, online state and catalogue again, then calls `write.ota.upgrade` for exactly one DID. The manufacturer determines whether an update is eligible and which version/component is installed; there is no version selection, downgrade, backup or force flash. No arbitrary download URLs and no firmware binaries.
- Reads `query.ota.upgrade` for status and progress and refreshes the installed version from the cloud. A submitted request does not mean success. Polls every 10 minutes normally and every 30 seconds during an active/pending upgrade; waits 3 minutes before permitting another request if submission was uncertain.
- Does not install automatically. Do not disconnect power during an upgrade.

The HomeKit device may report a shorter firmware version than the cloud. The update entity uses the complete cloud version. FP2 radar and main firmware may have separate releases, and the cloud decides which are eligible.

## Troubleshooting

- If setup cannot request a code, confirm that App ID / Key ID / App Key belong to an approved Aqara Open Platform application in the correct region.
- If the code or read-only validation fails, obtain a new code by restarting setup, and check device/OTA API access. If authorization expires and refresh fails, remove and re-add the integration. This does not remove HomeKit or reset FP2.
- A catalogue release may not yet be offered to your device. If Aqara rejects the request or the installed version does not change, check Aqara Home; do not repeatedly retry.
- The official Aqara Home app remains the supported update method if the open API does not allow upgrading the FP2.
- Access tokens and app secrets reside in HA config entry storage, like other HA integration credentials. Protect backups; never publish credentials, full device IDs, screenshots or token dumps in issues. No diagnostics export is implemented.

## Sources

- [Aqara Open API: firmware management](https://opendoc.aqara.com/en/docs/developmanual/apiDocument/FirmwareManagement.html)
- [Aqara Open API: signing](https://opendoc.aqara.com/en/docs/developmanual/apiIntroduction/signGenerationRules.html)
- [Aqara Open API: account authorization](https://opendoc.aqara.cn/en/docs/developmanual/authManagement/aqaraauthMode.html)
- [Aqara Open API: device management](https://opendoc.aqara.com/en/docs/developmanual/apiDocument/DeviceManagement.html)
- [Aqara FP2 HomeKit service reference](https://github.com/ebaauw/fp2-proxy/wiki/Aqara-FP2)
- [Home Assistant update entity](https://developers.home-assistant.io/docs/core/entity/update/)

Unofficial community integration. Not affiliated with Aqara or Home Assistant.
