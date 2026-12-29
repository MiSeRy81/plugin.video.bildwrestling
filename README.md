# BILD Wrestling – WWE & AAA für Kodi

Inoffizielles Video-Add-on von **MiSeRy** für Kodi mit BILDplus-Anmeldung und direkter Wiedergabe von WWE RAW, SmackDown, NXT und AAA. Ein gültiges BILDplus-Abonnement ist erforderlich.

## Download und Installation

**[Installations-ZIP für Kodi herunterladen](https://github.com/MiSeRy81/plugin.video.bildwrestling/releases/download/v0.3.5/plugin.video.bildwrestling-0.3.5.zip)** · [Release v0.3.5](https://github.com/MiSeRy81/plugin.video.bildwrestling/releases/tag/v0.3.5) · [SHA-256-Prüfsummen](SHA256SUMS.txt)

1. Die Datei `plugin.video.bildwrestling-0.3.5.zip` herunterladen und ungeöffnet auf das Kodi-Gerät übertragen.
2. In Kodi unter **Add-ons → Aus ZIP-Datei installieren** die ZIP auswählen.
3. Kodi vollständig beenden und neu starten.
4. Unter **Video-Add-ons → BILD Wrestling → Konto & Einstellungen** den **Anmeldestatus prüfen**. Bei einer Neuinstallation **BILDplus anmelden** wählen.
5. Eine Folge auswählen und im Kodi-Player ansehen.

## Neu in Version 0.3.5

- **AAA Wrestling** heißt im Hauptmenü jetzt **AAA**. Das Bild und die Folgen bleiben gleich.
- **Diagnose & Hilfe** entfällt. Unter **Konto & Einstellungen** findest du jetzt **BILDplus anmelden**, **Anmeldestatus prüfen**, **Abmelden** und **Videoqualität**.
- Kodi zeigt Fehlermeldungen direkt bei der jeweiligen Aktion an. Die gespeicherte Anmeldung und die gewählte Videoqualität bleiben beim Update erhalten.

## Anmeldung seit Version 0.3.4

- Auf Android TV und anderen Plattformen außer Windows übernimmt das Add-on nach einer erfolgreichen Kontoprüfung aktualisierte Sitzungscookies. Eine gespeicherte Anmeldung aus Version 0.3.3 bleibt erhalten.
- Lehnt BILD die gespeicherte Sitzung mit HTTP 401 ab, versucht das Add-on auf diesen Plattformen einmal pro Prüfung, eine noch gültige myPass-Anmeldung zu übernehmen. BILD muss Sitzung und Abo erneut bestätigen.
- Bei Bedarf bietet Kodi die Anmeldung direkt beim Start einer Folge an. Anschließend versucht das Add-on einmal, die Folge erneut zu starten. Verbindungsfehler lösen keine Anmeldeaufforderung aus.

**Datenschutz**

Das Passwort wird nie gespeichert. Windows verschlüsselt die Sitzung mit DPAPI. Auf anderen Plattformen liegen die Sitzungscookies **unverschlüsselt im lokalen Kodi-Profil**. Verwende das Add-on deshalb nur auf vertrauenswürdigen Geräten. Über **Konto & Einstellungen → Abmelden** kannst du die lokale Sitzung löschen.

## Funktionen

- Gemeinsamer Katalog für WWE RAW, SmackDown, NXT und AAA mit Suche nach älteren verlinkten Folgen.
- Anmeldung bei BILDplus über myPass direkt in Kodi.
- Autorisierte HLS-, MP4- und WebM-Wiedergabe im Kodi-Player mit wählbarer Videoqualität.
- Eigene Bilder für jede Kategorie und eine direkte Prüfung des Anmeldestatus.

## Plattformen und Teststand

Das Add-on ist für Kodi 21 (Omega) und 22 (Piers) vorgesehen. Das Manifest unterstützt alle Plattformen. Der Kodi-Build muss Python-Dienste und lokale TCP-Verbindungen zulassen.

- **Version 0.3.5** wurde mit einer simulierten Kodi-Oberfläche, simulierten Anbieterantworten und einem lokalen HTTP-Dienst geprüft. Ein Gerätetest mit einem echten BILDplus-Konto steht für diese Version aus.
- **waipu.tv-Stick mit Android TV** – Die Speicherung der Anmeldung funktionierte in Version 0.3.3. Auch Version 0.2.8 wurde auf dem Stick erprobt.
- **Windows** – SmackDown lief mit Version 0.3.2 in 1920 × 1080 (H.264, 5,8 Mbit/s). Mit Version 0.2.5 wurden die Anmeldung und die Wiedergabe unter Kodi 21.3 bestätigt.

Auf weiteren Geräten, darunter Fire TV, Linux, macOS, LibreELEC und CoreELEC, stehen Praxistests noch aus. Die Wiedergabe hängt von der Freigabe durch BILD, dem Abonnement und dem Videoplayer ab.

Das Add-on ist **kein offizielles Produkt von BILD, WWE, AAA oder Kodi**. Es enthält keine Videos, Zugangsdaten, gespeicherten Sitzungen oder temporäre Stream-Links und umgeht weder Bezahlschranken noch DRM.

[Technische Dokumentation](plugin.video.bildwrestling/README.md) · [Alle Releases](https://github.com/MiSeRy81/plugin.video.bildwrestling/releases) · [MIT-Lizenz](LICENSE)
