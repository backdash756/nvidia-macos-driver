# Technische Referenz und historische NullMoth-3.3-Messungen

Die aktuelle stabile Produktivreferenz ist Custom 3.4.1. Die [Abnahme 066](ABNAHME-3.4.1-066.md) dokumentiert Freigabe, Buildidentitäten und unveränderte 30 Pflichtpatches; die folgenden 3.3-Messungen bleiben als Vergleichsbasis erhalten.

Vier 4K-Displays auf GB203 (10de:2c02). UltraGear direkt über DisplayPort mit 180 Hz, zwei weitere Zweige über DP-HDMI und der TV über AVR, je 60 Hz. Die letzten bestätigten Namen sind LG ULTRAGEAR, LG ULTRAFINE, HDMI MATRIX und DENON-AVR.

| Kext | Offizieller 3.3-Ausgangsstand | Abgenommene Custom-Referenz 032 |
| --- | --- | --- |
| NVRM | `7B01D80D-3770-32C3-BB83-CF871C78E78D` | `BC930DBC-1440-37F0-9397-71271F0A3D0D` |
| NVRMFB | `5892338C-F15B-3AE5-9C17-216802745621` | `7FBC28A7-F136-3F26-9816-0E435DB69368` |
| NVAccel | `E8D701C8-FB9C-3EA2-8BF3-F439DDAE6A76` | `E23AFCBC-FD59-3C86-998C-7D7415666CAF` |
| NMXAudio | `1737D9F3-C9D8-3D72-ACCF-514C4C18FE48` | dieselbe UUID, Gerätebindung über Info.plist |

Die damalige Basis war v3.3 (`8e5351e1367fa00663312415f3a371cf7aebfa05`). Der damals installierte 3.3-Stand verwendet das separat abgenommene BUG-001-Userland-Paar und die späteren NVRM/NVRMFB-Binärdateien aus 032. Der NVIDIA-Build verwendet 620.70.06. Der Wiederholungsbuild aus einem frischen Archiv hat 1121 RM- und 225 NVKMS-Objekte ohne Kompilierfehler erzeugt.

## H.264-Hardwareabnahme

Der damals produktive 3.3-Build enthält BUG-001. IINA und VLC dekodierten die Referenzszene ohne sichtbare Artefakte bei 0,59–0,73 ms NVDEC-Engine-Zeit pro Frame. Ein einzelner Timeout (`-12909`, 1000 ms) blieb ohne beobachtete Auswirkung. [Hardwareabnahme und Rückweg](BUG-001-ABNAHME.md)

## Sleep-/Wake-/HDA-Abnahme

Der Quellstand `81e7ce778180520a097d4f1a3fcb7cb1f7fc36db` ist unter `wake-accepted/3.3-four-head-032` erhalten. Vier-Monitor-Wake in 2,275 s wurde durch zwei aufeinanderfolgende Läufe von 2,259 und 2,275 s bestätigt. Die native Controller-Post-Power-Prüfung korrigierte die nach der GPU-Frühprüfung veränderte MSI-Route, HDA quittierte nach 463/464 ms. [Detailnachweise und Binäridentitäten](WAKE-ACCEPTANCE-032.md). Die Langzeitabnahme bleibt offen. Der Hotplug-Kandidat `4d2bdad7` wurde gebaut und lokal geprüft, aber nicht installiert.

## Messungen vor Wake-Abnahme 032

Der gesonderte [Leerlaufvergleich für die NVK-Energieoption](boost.md) dokumentiert 55,11 W → 34,79 W bei unverändertem Viermonitorbetrieb.

Die Vergleiche stammen aus verschiedenen Lastläufen mit Rendering und manueller Fensterbewegung. Die Werte hängen vom Aufbau, Testfenster und der Last ab.

| Messung | Vergleichsstand | Korrigierter Stand |
| --- | ---: | ---: |
| HOME-Latch vor Kopie im gepaarten Trace | 158/220 | 0/118 |
| Unsichere HOME-Wechsel im Strict-Vergleich | 401 Versuche | 0 zugelassen |
| Lock-bedingte ausgelassene Frames, Cache-A/B, gleich lange Auswertefenster | 209 | 0 |
| Auflösungen des VRAM-Backings unter Lock, Cache-A/B | 509 | 0 |
| Maximale UltraGear-Flip-Lock-Wartezeit, 95,9 s | 481,55 ms | 16,69 ms |
| Flip-Lock-Wartezeiten ab 20 ms, 95,9 s | 356 | 0 |
| Cursor-Lock-Wartezeiten ab 20 ms, 95,9 s | 191 | 0 |

Der letzte Viermonitor-Lauf umfasste 145 s. Im 95,9-s-Lastfenster wurden 14 193 Latches gemessen. Keine gemeldete Bildstörung, keine neuen Latch-Timeouts, HOME-Kopien, Lock-Misses oder Async-Refusals im letzten Lauf. Der globale GPU-Wartezähler stieg um drei. Der Present-Trace konnte ihm keinen Timeout zuordnen. Frühere Traces enthielten angenommene Direktflips nach rund 100 ms GPU-Wartezeit ohne vorherige Ready-Meldung. Daraus folgt keine belastbare Zuordnung zu einem sichtbaren Fehler. Einige Heads nutzen trotz registriertem Hardware-VBlank-Callback einen Timer. Die Zuordnung wechselte über Neustarts. Ein vergleichbarer Zweimonitor-Trace und die langfristige Stabilität stehen offen.

Die HOME-Rückkehr vor den neuen Pixeln erklärt, wie auf Direkt-Scanout längere Zeit unberührter Inhalt erneut sichtbar werden kann. Die Aufzeichnung enthält keine Pixel und ordnet den konkreten minutenalten Desktop keinem einzelnen Surface-Ereignis zu. Bei `-nvrmnoflip` blieb der Kopierpfad aktiv. Die Resultate früher Tests variierten zwischen ruhigem Bild mit starker Ruckelneigung und weiter auftretenden Schwarzbildern. Die gezielte Mehrmonitoränderung verkürzte die gemeinsame Lock-Belegung, ohne den Direktpfad global abzuschalten.

## Installationschronik

| Datum | Build-ID (Präfix) | Befund |
| --- | --- | --- |
| 9. Dezember | NVRM `2B3A98BB`, NVRMFB `47734C88`, NMXAudio `1737D9F3` | 4K180 und ELD-Port. Erst gezielte Plist-Korrektur liefert die Namen. |
| 9. Dezember | NVAccel `C80AA863`, NVRMFB `BFF68F73` | Gepaarter Surface-/HOME-A/B-Diagnosebuild. |
| 10. Dezember | NVRMFB `74D3FE72` | VBlank-, Cursor- und Head-Instrumentierung. |
| 10. Dezember | NVAccel `F070CBA7` | Strikte Prüfung der HOME-Kopierquelle. |
| 10. Dezember | NVAccel `0D4FF542` | Direkt-Scanout bei Accelerator-Lock-Konflikt halten. Experimentelle Direkt-Fence bleibt deaktiviert. |
| 10. Dezember | NVAccel `804EB17F` | Drei erprobte Startup-Werte dauerhaft aktiv. |
| 10. Dezember | NVAccel `E23AFCBC` | Surface-Mapping-Cache auf 16 Einträge. |
| 10. Dezember | NVAccel `11ED5E95` | Separater GPU-Warte-Trace. Nur gebaut. |
| 10. Dezember | NVRMFB `62BF30E9` | Display-Gate-Diagnose (Warte- und Haltezeit). |
| 12. Dezember | NVRMFB `AC4E2192` | Verzögerte Flip-Bestätigung für reguläre Direktflips ab drei geeigneten Displays desselben Geräts. |
| 17. Dezember | BUG-001 `70c8890c` | Abgenommenes H.264-Userland-Paar. |
| 24. Dezember | NVRM `BC930DBC`, NVRMFB `7FBC28A7` | Gemeinsamer Paarbuild aus 032, Vier-Monitor-Wake und Wiederholbarkeit bestätigt. |

Die öffentliche Referenz archiviert die Quellpatches. Der private Arbeitsindex verweist auf die ursprünglichen Messungen, Buildlogs und vorhandenen Backups. Die gemeinsame Trace-Headerdatei enthält die Vereinigung der in den unabhängig erstellten Kexts verwendeten Event-Nummern. Die produktive Ereigniscodierung blieb gleich. Der GPU-Wartepatch für Ereignis 33 bleibt im Archiv. Die Diagnose arbeitet mit privilegierten Opt-in-Snapshots. Rohdaten können Speicheradressen enthalten und bleiben lokal.

## VideoToolbox auf GB203 – 30.12.2026

**Offen für Standard-FFmpeg.** Tahoe 25G450, Custom 3.4.1, FFmpeg 9.0.2 und libavcodec 63.1.102.
Keine Änderung an den 30 Pflichtpatches. Ein zusätzlicher Treiberpatch setzt eine erfolgreiche Abnahme mit dem unveränderten Client voraus.

* Bei kaltem AVC-Encoding lädt der Standardprozess laut dyld vor Create −12908 weder das Metal-Plugin noch die NullMoth-Codecs. Eine Änderung innerhalb der Metal-Geräteinitialisierung allein kann diesen Aufruf nicht reparieren. Bei HEVC-Encoding und den Decoderproben werden die Bibliotheken geladen. Das beweist keine rechtzeitige Auswahl. Die [Video-Bibliotheken](../docs/PROVENANCE.md) für GB203 werden teilweise außerhalb des Baums gebaut.
* Nach Metal-Initialisierung liefern je Codec beide Auflösungen Hardware-Samples. Die unabhängige Suche gelingt vor Create, scheitert während der aktiven Sitzung auch mit expliziter Anbieter-ID und gelingt unmittelbar nach Invalidate wieder. Die aktive Sitzung liefert 65 AVC- bzw. 64 HEVC-Schlüssel einschließlich AverageBitRate. Diese API ist von der separaten Suche in FFmpeg zu unterscheiden.
* Eine isolierte Client-Variante mit früher Geräteinitialisierung und an NullMoth-ID und Hardwarewert gebundener Sitzungsabfrage besteht die vier Encode-Fälle (je acht Bilder) und je 900 Bilder in 720p. Standard scheitert bei allen sechs Fällen. Keine Freigabe der Variante als Systemersatz.
* AVC mit Hardwarepflicht gelingt im Vergleichsclient roh, als MP4 ohne Discard-Markierung und mit 300 Referenzbildern. Beim Remux des einzigen IDR mit Stream Copy die Bildzahl der Softwarekontrolle prüfen. Die ursprüngliche MP4 mit Edit List hat trotz Exit 0 kein ausgegebenes Bild.
* FFmpeg setzt bei HEVC standardmäßig Enable statt Require. Der streng instrumentierte Client verlangt Require und prüft zusätzlich die Hardwareeigenschaft. 5/5 Bilder in 720p und 8/8 in UHD sowie eine wiederholte UHD-Sequenz mit 900/900 Bildern gelangen. Beim bewegten 720p-Langlauf meldete nvd265 nach 515 Bildern Timeout und VT −12909. Derselbe Stream bestand mit zweifacher Echtzeit-Zuführung 900/900. Die Ursache bleibt offen. Kein generelles Tempolimit daraus ableiten.

### Prüfung bei Updates

BUG-001 samt GB203-Auswahl und XPC-Pfad erhalten. Kaltstart, Registrierung, Suche vor und während der Sitzung sowie Hardwareverwendung getrennt messen. Zusätzlich zu den Hosttests lässt sich die Auswertung ohne GPU prüfen.

```sh
python3 -B custom/diagnostics/test_vt_decode.py
python3 custom/diagnostics/check_vt_decode.py decode.log download.md5 software.md5 300 0
```

Der letzte Parameter ist der tatsächliche CLI-Exit. Voraussetzung sind das ausführliche Protokoll mit Create- und Hardwarestatus pro Sitzung sowie zwei framemd5-Dateien in NV12 für dieselbe Eingabe. Der Prüfer lehnt fehlende Statusangaben, Softwarebetrieb, Timeouts, unvollständige Ausgabe und abweichenden Bildinhalt ab. Dieser Offline-Test ersetzt keine Hardwareabnahme.
