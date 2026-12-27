# BILD Wrestling – WWE & AAA für Kodi

Inoffizielles Video-Add-on von **MiSeRy** für Kodi mit BILDplus-Anmeldung und direkter Wiedergabe von WWE RAW, SmackDown, NXT und AAA Wrestling. Ein gültiges BILDplus-Abonnement ist erforderlich.

## Download und Installation

**[Version 0.3.2 – GitHub-Release](https://github.com/MiSeRy81/plugin.video.bildwrestling/releases/tag/v0.3.2)** · [Installations-ZIP](https://github.com/MiSeRy81/plugin.video.bildwrestling/releases/download/v0.3.2/plugin.video.bildwrestling-0.3.2.zip)

1. Die Installations-ZIP herunterladen (nicht entpacken).
2. In Kodi unter **Add-ons → Aus ZIP-Datei installieren** die ZIP auswählen.
3. Kodi vollständig neu starten.
4. **Video-Add-ons → BILD Wrestling → Konto & Einstellungen → BILDplus anmelden** öffnen.
5. Eine Folge auswählen und direkt im Kodi-Player ansehen.

## Funktionen

- WWE RAW, SmackDown, NXT und AAA Wrestling, mit gemeinsamem Katalog und Suche nach älteren verlinkten Folgen.
- Reguläre BILDplus-/myPass-Anmeldung in Kodi; kein externes Browserfenster.
- Autorisierte HLS-, MP4- und WebM-Wiedergabe im Kodi-Player; HLS bis 1080p mit MP4 als Rückfalloption.
- Eigene Kategorie-Grafiken, Konto- und Netzwerkdiagnose.

## Plattformen und Teststand

Version 0.3.2 ist für alle Kodi-Plattformen im Add-on-Manifest freigegeben. Vorgesehene Geräte: Windows, Linux, macOS, Android/Android TV, Fire TV, LibreELEC und CoreELEC; weitere Plattformen wie iOS/tvOS sind experimentell und setzen einen Kodi-Build mit Python-Dienst und lokalem TCP voraus. Ziel sind Kodi 21 (Omega) und 22 (Piers).

**Erfolgreich getestete Geräte:**

- Windows: Version 0.3.2 mit SmackDown in 1920 × 1080 (H.264, 5,8 Mbit/s) bestätigt. Fire TV und Langzeitwiedergabe noch offen.

- Windows-PC mit Kodi 21.3: BILDplus-Anmeldung und SmackDown-Wiedergabe in Version 0.2.5 praktisch erprobt.
- waipu.tv-Stick (Android TV) mit Kodi: Version 0.2.8 erfolgreich im Praxistest bestätigt (MiSeRy, 26.12.2026).

Die neue plattformunabhängige Sitzungsverwaltung wurde zusätzlich mit synthetischen Daten und einem echten lokalen HTTP-Dienst getestet. Auf weiteren Geräten (z. B. Fire TV, Linux, macOS, LibreELEC, CoreELEC) stehen Praxistests noch aus. Die Verfügbarkeit hängt von der BILD-Freigabe, dem Abonnement und dem Videoplayer ab.

Windows behält die verschlüsselte DPAPI-Sitzung. Auf anderen Plattformen bleibt die Sitzung ausschließlich im Arbeitsspeicher von Kodi; nach einem vollständigen Kodi-Neustart erneut anmelden. Keine Passwörter werden gespeichert.

Das Add-on ist **kein offizielles Produkt von BILD, WWE, AAA oder Kodi**. Es enthält keine Videos, Zugangsdaten, gespeicherten Sitzungen oder temporäre Stream-Links und umgeht weder Bezahlschranken noch DRM.

[Technische Dokumentation](plugin.video.bildwrestling/README.md) · [MIT-Lizenz](LICENSE)
