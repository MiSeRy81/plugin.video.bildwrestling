# BILD Wrestling – WWE & AAA für Kodi
Version 0.3.4 · MiSeRy – inoffizieller Entwicklungsstand, kein offizielles BILD-Produkt.

## Installation
1. Die ZIP-Datei auf das Kodi-Gerät laden, nicht entpacken.
2. In Kodi unter **Add-ons → Aus ZIP-Datei installieren** die ZIP-Datei der Version 0.3.4 auswählen. Unbekannte Quellen müssen für die Installation erlaubt sein.
3. Kodi vollständig beenden und neu starten, damit der lokale Wiedergabedienst gestartet wird.
4. Unter **Video-Add-ons → BILD Wrestling → Konto & Einstellungen** den **Anmeldestatus prüfen**. Bei einer Neuinstallation **BILDplus anmelden** wählen.
5. Die Zugangsdaten **nur in Kodi** eingeben. Nicht in Chat-Nachrichten oder Logdateien teilen. Der Add-on-Dialog zeigt an, ob BILD die Sitzung und das Abo bestätigt hat.
6. RAW, SmackDown, NXT oder AAA auswählen und eine Folge anklicken. Bei freigegebener kompatibler Videoquelle spielt der native Kodi-Player sie ab.

## Änderungen in Version 0.3.4

Die Version übernimmt die lokale Sitzung aus 0.3.3. Auf Android, Android TV und anderen Plattformen außer Windows speichert der Dienst aktualisierte BILD-Cookies nach einer erfolgreichen Prüfung von Anmeldung und Abo. Auf Windows bleibt die bisherige Speicherung über DPAPI erhalten.

Wenn die Kontoprüfung HTTP 401 meldet, versucht das Add-on außerhalb von Windows einmal pro Prüfung, eine noch gültige myPass-Anmeldung über den bisherigen BILD-Sitzungsdienst zu übernehmen. Dazu verwendet es ausschließlich vorhandene Cookies. Nur eine erfolgreiche erneute Konto- und Aboprüfung gibt die Wiedergabe frei. Lehnt BILD die Sitzung weiter ab, bietet Kodi bei der Statusprüfung oder beim Start einer Folge eine neue Anmeldung an. Nach erfolgreicher Anmeldung versucht es, die gewählte Folge einmal erneut zu starten. Wird ein laufender Stream unterbrochen, bitte die Folge erneut auswählen.

Bei Verbindungsfehlern, Serverfehlern und abgelehnter Videofreigabe startet keine automatische Neuanmeldung. Eine fehlgeschlagene Prüfung überschreibt die zuletzt gespeicherte Sitzung nicht. Mit **Abmelden** entfernst du sie vom Gerät.

## Experimenteller Anmeldeweg
Der offizielle myPass-Anbieter liefert ein Passwort-Login-Formular über den öffentlichen Ory/Kratos-HTTP-Endpunkt. Diese Beta reproduziert den regulären **Cookie-basierten Web-Login über HTTPS in Kodi selbst**, inklusive CSRF-Wert und unveränderter serverseitiger Prüfung. Die von der offiziellen Anmeldung verwendeten Angaben zu den BILD-Bedingungen werden erst nach ausdrücklicher Bestätigung im Kodi-Dialog übermittelt. Es wird kein externer Browser gestartet. Der native Ory-Login-Endpunkt antwortete ebenfalls, stellt aber nicht nachweislich die für BILD-Video benötigte Web-Sitzung aus; deshalb wird hier der Cookie-Flow verwendet. Die reguläre Sitzungsweiterleitung im Ory-Feld redirect_browser_to wird anhand der zuvor angeforderten BILD-Sitzungsadresse geprüft. Dieser Ablauf ist nicht als offizielle Kodi-Integration dokumentiert und kann vom Anbieter abgelehnt werden.

Passwörter werden nicht in Dateien, Logs oder Einstellungen gespeichert. Unter Windows werden bestätigte Sitzungscookies wie bisher mittels DPAPI für den aktuellen Windows-Benutzer verschlüsselt; eine vorhandene Windows-Sitzung bleibt kompatibel. Ab 0.3.3 werden Cookies auf anderen Plattformen unverschlüsselt im lokalen Kodi-Profil mit restriktiven Dateirechten (soweit unterstützt) gespeichert. Nur auf vertrauenswürdigen Geräten verwenden. Der Austausch zwischen Add-on und Dienst erfolgt ausschließlich über 127.0.0.1, einen zufälligen Port und einen separaten zufälligen lokalen Zugriffsschlüssel; keine Cookies werden in der Dienstbeschreibung gespeichert oder an den Player ausgegeben. Nach einem Kodi-Neustart wird die gespeicherte Sitzung wieder geladen, sofern sie noch gültig ist. Die Sitzung kann jederzeit im Add-on entfernt werden. Das entfernt sie lokal, beendet aber nicht alle anderen angemeldeten BILD-Geräte. Bei abgelaufenen Sitzungen bitte erneut anmelden.

Die offizielle myPass-E-Mail-Code-Verifizierung (wenn als show_verification_ui geliefert) wird in Kodi angeboten. Eine Code-Anforderung erfolgt nur auf Bestätigung, der Code wird nur an das offizielle myPass-Formular gesendet und nicht gespeichert. Erst ein vom Anbieter als bestanden gemeldeter Schritt erlaubt das Fortsetzen der Anmeldung. Falls myPass danach erneutes Anmelden verlangt, erfolgt dies ebenfalls in Kodi. CAPTCHA, Konto-Verknüpfungen, andere Verifikations-, Zustimmungs- oder MFA-Schritte werden nicht umgangen. Nicht unterstützte Schritte werden mit einer bereinigten Diagnose gemeldet.

## Plattformen
Das Add-on enthält ausschließlich Python und eigene Bilddateien, verwendet keine externen Binär-Abhängigkeiten und ist im Manifest für alle Kodi-Plattformen freigegeben. Zielplattformen: Windows, Linux, macOS, Android/Android TV, Fire TV, LibreELEC, CoreELEC sowie weitere Kodi-21/22-Geräte mit Python-3-Diensten und lokalem TCP. iOS/tvOS und andere Geräte sind experimentell; ihre jeweiligen Kodi-Builds müssen Drittanbieter-Add-ons, Python-Dienste und den lokalen Wiedergabedienst unterstützen. Die Freigabe ist keine Bestätigung der Funktion auf jedem Gerät.

## Native Wiedergabe
Der lokale Wiedergabedienst bestätigt über den BILD-Kontodienst und die erhaltenen Berechtigungsdaten die aktive BILDplus-Berechtigung. Dann liest er die von der offiziellen Folgenseite deklarierte Video-Adresse aus und prüft, ob der Anbieter einen progressiven MP4-/WebM-Stream oder eine HLS-Playlist freigibt. Er übergibt die Daten nur auf Anforderung des Kodi-Players, mit unverändertem Zugriffsschutz und Range-Anfragen für das Spulen. Es werden keine Videos gespeichert, keine Bezahlschranken umgangen, keine Tokens erzeugt und keine DRM-Schutzinformationen entfernt. Der Dienst hört ausschließlich auf 127.0.0.1, startet einen zufälligen lokalen Port und nutzt zufällige Wiedergabetickets. Login-Cookies und Medien-URLs werden nicht an Kodi-Player-URLs angehängt.

Der Player unterstützt **autorisierte MP4-, WebM- und HLS-Quellen**. HLS-Playlists und ihre Segmente laufen über lokale, zufällige Verweise. Unveränderte Standard-AES-128-HLS-Verschlüsselung ist zulässig; DRM, SAMPLE-AES, DASH und andere Lizenzverfahren werden nicht umgangen oder unterstützt. Anmeldung und autorisierte SmackDown-Wiedergabe wurden mit Version 0.2.5 auf dem Windows-PC des Nutzers erfolgreich bestätigt; nicht alle Folgen/Formate sind getestet. Der übermittelte Beispiel-Streamlink wird nicht im Add-on gespeichert; jede Wiedergabe erfordert eine neue Freigabe durch BILD.

## Katalog
- Vier Kategorien für RAW, SmackDown, NXT und AAA plus gemeinsamer Katalog.
- Automatischer Abruf der aktuellen offiziellen BILD-Wrestlingseite mit zehn Minuten Cache, Aktualisierung auf Abruf.
- Datum, Titel, Laufzeit und Thumbnail soweit öffentlich bereitgestellt.
- Ältere Folgen: folgt bis zu 20 verlinkten Empfehlungen je Sendung; kein garantiert vollständiges historisches Archiv.

## Fehlerdiagnose
- „Konto & Einstellungen → Anmeldestatus prüfen“ kontrolliert die Sitzung. „Diagnose & Hilfe → Anmeldediagnose“ zeigt die bereinigte HTTP- und Fehler-ID des myPass-Dienstes, ohne Rohantworten oder sensible Daten zu speichern.
- „Diagnose & Hilfe → Netzwerktest“ prüft DNS, offiziellen Katalog, myPass-Startformular und die Erreichbarkeit des lokalen Wiedergabedienstes.
- „Diagnose & Hilfe → Wiedergabediagnose“ enthält eine konkrete, bereinigte Fehlermeldung. Falls nötig, melde nur diese Meldung; keine Passwörter, Kontocookies, Session-Tokens oder Stream-URLs teilen.
- Blockierte Weiterleitungen zeigen nur Schritt, HTTP-Code, Protokoll und geprüften Hostnamen an. Vollständige URLs, Pfade, Query-Parameter, Tokens und Cookies werden nicht angezeigt. Ausschließlich offizielle HTTPS-Weiterleitungen innerhalb des BILD-/CDN-Domainbereichs werden zugelassen. DNS und AdGuard werden nicht verändert. BILD kann bei nicht erreichbaren Anmelde- oder Videodiensten keine Freigabe durchführen.
- Wenn der lokale Dienst nicht erreichbar ist, Kodi komplett neu starten.

## Teststand

Die Änderungen in 0.3.4 wurden lokal mit simulierten Anbieterantworten und dem lokalen HTTP-Dienst geprüft. Ein Gerätetest mit einem echten BILDplus-Konto steht für diese Version aus.

Der öffentliche myPass-Startaufruf wurde ohne Zugangsdaten erfolgreich abgerufen und die Passwort-Felder/CSRF-Struktur wurden überprüft. Die Wiedergabe-Übergabe, Cookieserialisierung, URL-Einschränkungen, Range-Transport und Fehlerpfade werden mit Testdaten geprüft. Die Anmeldung und echte SmackDown-Wiedergabe wurden in Version 0.2.5 von einem Nutzer unter Kodi 21.3 auf Windows erfolgreich erprobt. Version 0.2.6 änderte nur die Kodi-Menüführung und Metadaten; Version 0.2.7 ersetzt die vier Sendungs-Icons durch eigene Grafiken. Version 0.2.8 entfernt die Windows-Plattformbeschränkung und ergänzt die lokale In-Memory-Sitzung. Der portable Dienst und die Sitzungs-API wurden mit echten lokalen HTTP-Verbindungen und synthetischen Kontodaten getestet; Windows-DPAPI mit Test-Doubles. Echte BILDplus-Anmeldung und Videowiedergabe auf anderen Geräten sind noch nicht bestätigt. Andere Folgen/Formate bleiben unbestätigt.

Quellen: https://signin.auth.bild.de/login ; https://www.ory.com/docs/network/kratos/reference/api/update-login-flow ; https://www.ory.com/docs/network/kratos/reference/api/create-browser-login-flow ; https://learn.microsoft.com/de-de/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata ; https://m.bild.de/sport/mehr-sport/wrestling/home-45315290.bildMobile.html

Nicht von BILD, WWE, AAA oder Kodi herausgegeben oder unterstützt. Namen dienen der Identifikation. Es sind keine Original-Logos, Wrestling-Videos, Zugangsdaten oder Session-Tokens enthalten.
