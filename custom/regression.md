# Technische Referenz und historische NullMoth-3.3-Messungen

Die aktuelle stabile Produktivreferenz ist [Custom 3.4.1 · Stand U](STAND-U-INTEGRATION.md) mit 33 bisherigen Pflichtpatches und 39 Stand-U-Patches. [086](#086--pixel-sampler) bleibt als historische Referenz erhalten. Die [Abnahme 066](ABNAHME-3.4.1-066.md) dokumentiert Freigabe, Buildidentitäten und unveränderte 30 Pflichtpatches; die folgenden 3.3-Messungen bleiben als Vergleichsbasis erhalten.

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
Messstand 082 vor der separaten HEVC-Korrektur. Die Standard-FFmpeg-Abnahme bleibt offen.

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

## 083 · HEVC auf GB203

**Abgenommen ist die HEVC-Übermittlung im Treiber.** Auf 25G450 wurde ausschließlich das signierte Metal-Bundle atomar gewechselt. Von 28 Dateien unterscheiden sich der Decoder, die Ressourcensignatur und der Signaturbereich des Plugin-Programms. Der Programmteil des Plugins, BUG-001, alle Kexts und die Startsammlung bleiben unverändert. Keine erneute Vollabnahme von Wake, Dualboot, Displays, Audio, DeckLink oder Playern.

Die Originalbibliothek setzt nach dem GPPut-Store einen Speicherzaun und benachrichtigt danach den Kanal. Das entspricht dem im [NVK-Port](../nvk/nvk-macos.patch) beschriebenen Risiko, dass eine weitergeleitete Schreiboperation beim Eintreffen der Benachrichtigung noch aussteht. Ein direkter Busnachweis liegt nicht vor. Der neue Build liest GPPut nach dem Zaun und vor der Benachrichtigung zurück. Der Platz dafür stammt vom redundanten erneuten Laden des noch in EAX gehaltenen Index. Kein längerer Timeout, keine Wiederholung der Dekodierung, keine Bildverwerfung und keine Drosselung. GPGet allein ist auf Blackwell kein Abschlussnachweis.

[Buildschritt](hevc_submit.py) für den separat ausgelieferten Decoder mit festem Eingabe- und Ausgabe-SHA-256, eindeutiger Instruktionsfolge, unveränderter Länge und erneuter Ad-hoc-Signatur wie im Ausgangspaket. Build und Preflight prüfen Ergebnis und Bundle. Der Quellstand ba4e5141 enthält alle 31 Pflichtpatches. 29 Hosttests und 98 Paketdateien geprüft. [Regressionstest](test_hevc_submit.py) und [Bildprüfung](diagnostics/check_vt_decode.py).

| Ungebremster Test mit Hardwarepflicht | Ergebnis |
|---|---|
| Auslieferungsstand 720p, zwei Prozesse | Timeout nach 515 bzw. 369 Bildern |
| Gleicher Vergleichsclient und gleiche Registrierung, Original | Timeout nach 1.377 von 9.000 Bildern |
| Gleicher Vergleichsclient, korrigierte Bibliothek | 3 × 900 und 9.000 von 9.000 |
| Installiertes Bundle, normale Anbieterwahl im strikten Testclient | 9.000 von 9.000 in 720p und 8 von 8 in UHD |
| Native AVC-Kontrolle und Metal | HW 1, Callback 0, Bild erhalten, Blit verifiziert |

Die 9.000 Bilder sind zehn Durchläufe derselben bewegten 900-Bild-Sequenz in einem Prozess. Die NV12-Prüfsummen stimmen für alle ausgegebenen Bilder mit dem Softwaredecode überein. Standard-FFmpeg lieferte weiterhin fünf HEVC-Bilder, ohne positiven Hardwarebeleg. Bei Rücknahme das komplette zuvor geprüfte Bundle aus dem 066-Referenzpaket wiederherstellen und die Signatur prüfen. Keine einzelne Dylib im versiegelten Bundle ersetzen.

### Grenzen der Standardanbindung

* Die einzige angebotene Geräteart ist videotoolbox. In FFmpeg 9.0.2 initialisiert vt_device_create ohne Gerätenamen kein Metal-Gerät. Mit explizitem -init_hw_device videotoolbox scheitern beide CLI-Encoder weiterhin bei Create mit −12908. Beim kalten AVC-Encoding ist vor dem Fehler kein NullMoth-Code geladen. Die professionelle Encoderregistrierung löst den Fehler im libavcodec-Test ebenfalls nicht.
* Eine vorgezogene Encoderliste oder Metal-Aufzählung ermöglicht Create. Die reguläre Anbieterausgabe belegt bei AVC und HEVC einen weiteren CreateInstance- und StartSession-Aufruf für die separate Suche. Die belegte Engine wird im selben Prozess abgewiesen. Die erste Sitzung kodiert weiterhin 5/5 Bilder. Kein Deaktivieren der Exklusivität ohne Nachweis sicherer Parallelität. NVEncVT_Register schaltet auf Blackwell keine alternativen Encoder frei.
* Der unveränderte Client verwendet bei HEVC Enable statt Require. Frühere Registrierung allein beseitigt weder die zweite Encoderöffnung noch erzwingt sie die Hardwarepflicht. Für die geprüften Pfade braucht es eine frühere Einbindung durch Client oder Plattform und einen geeigneten Abfrageweg. Der private Client demonstriert die Sitzungsabfrage. Die Messung schließt andere zukünftige Anbieterimplementierungen nicht aus. Keine Injektion und keine Änderung an der FFmpeg-Installation.

## 084 · NVENC auf GB203

Tahoe 25G450, RTX 5080, Custom 3.4.1, Build d987d81e, Tag custom-accepted/3.4.1-084. Der 32. Pflichtpatch `NM-NVENC-USERD-READBACK` liest in beiden geprüften Encoderbibliotheken GPPut nach der Speicherbarriere vor der GPU-Benachrichtigung zurück. Der Build prüft Eingangsdateien, Instruktionsfolge, signierte Ergebnisse und die Releaseentscheidung. Neue Anbieterstände benötigen eine erneute Prüfung. 30 Hosttests bestanden, 98 Paketdateien verifiziert. Nur das signierte NVMTLDriver-Bundle wurde atomar ersetzt. Rückweg über das vollständige geprüfte Bundle 083. Kexts, EFI, BUG-001 und die HEVC-Decoderkorrektur bleiben erhalten.

| Probe | AVC | HEVC |
|---|---|---|
| Originalanbieter, bewegtes 720p-Testbild, 30 fps | Timeout nach 1.091 Bildern | Timeout nach 384 Bildern |
| Gleicher Vergleichsclient mit korrigierten Anbietern | 4.500/4.500 | 4.500/4.500 |
| Installiert, privater FFmpeg-9.0.2-Client, Hardwarepflicht, 720p, Exit 0 | 4.500, min. SSIM 0,998270 | 4.500, min. SSIM 0,998351 |
| Privater Client, 720p und UHD, Hardwarewert 1, Sitzungsabfrage 0, Exit 0 | je 8/8 | je 8/8 |
| Striktes hwdownload nach NV12, Hardwarewert 1, Exit 0 | IDR roh und MP4 identisch, 300/300 mit Referenzbildern | 5/5 |
| Standard-FFmpeg 9.0.2, libavcodec 63.1.102, Kaltstart 720p | Create −12908, Exit 187 | Create −12908, Exit 187 |

Die fertigen Testdateien wurden vollständig dekodiert und auf Bildinhalt und Zeitstempel geprüft. Die Abnahme gilt für die NVENC-Übermittlung. Keine erneute System-, Player-, Wake- oder Dualboot-Abnahme.

**Registrierung.** Der Konstruktor in NVMTLDevice.m ist auf Decoderdienste begrenzt. Die Encoderregistrierung erfolgt bei Geräteinitialisierung. Beim beobachteten kalten AVC-Aufruf war das Plugin vor dem Fehler nicht geladen. Der HEVC-Lauf zeigte NVRM-Ausgaben, die keine erfolgreiche Codec-Registrierung belegen. Eine vorgezogene Encoderliste im privaten Client genügte zur Initialisierung. Dieser Befund belegt keine allgemeine Lösung innerhalb des Plugins.

**Zweite Instanz.** Mit und ohne InstanceLimit 1 lieferte die separate Anbieterabfrage vor und nach Sitzungsbelegung 65 AVC- bzw. 64 HEVC-Schlüssel, während der Sitzung −12908. Der private Client nutzt bei Hardwarepflicht und bestätigter Anbieter-ID com.nvmtl.videoencoder.avc.nvenc bzw. com.nvmtl.videoencoder.hevc.nvenc direkt VTSessionCopySupportedPropertyDictionary und prüft AverageBitRate. Beide Codecs lieferten bei avcodec_open2 zuerst 0, parallel −542398533 (VT −12908), danach 5/5 Pakete aus der ersten Sitzung und nach Freigabe erneut 0 und 5/5. Die Sperre bleibt aktiv. Für HEVC-Decode fordert der Client Hardware explizit an. Die Standardinstallation bleibt unverändert. Eine vollständige Standardanbindung ist offen.

### Nachprüfung zu 084 · Standard-FFmpeg 9.0.2 auf 25G450

Der AVC-Referenzstream scheiterte ohne Vorfilter mit Exit 178. Mit dem eingebauten Filter scale_vt in Standardgröße lieferte derselbe Aufruf 300/300 Bilder mit Exit 0. Der Filter erzeugt beim Initialisieren eine VTPixelTransferSession. Der Test benötigt weder CoreImage noch eine Sonderumgebung.

```bash
ffmpeg -nostdin -loglevel verbose -xerror -hwaccel videotoolbox \
  -hwaccel_output_format videotoolbox_vld -i refs.mp4 \
  -vf scale_vt,hwdownload,format=nv12 -f framemd5 refs.md5
```

Mit explizitem scale_vt=1280:720 kamen auch das rohe AVC-IDR, sein MP4-Gegenstück, 300 AVC-Referenzbilder und fünf HEVC-Bilder fehlerfrei an. Sämtliche NV12-Bildprüfsummen stimmen mit dem strikten Client aus 084 überein. FFmpeg fordert für AVC Hardware an. Bei HEVC erlaubt der Standardcode Software, daher bleibt der Hardwarebeleg auf den strikten Client begrenzt.

Bei 720p-Encoding mit Hardwarepflicht erreichten hwupload und scale_vt oder zwei gegenläufige transpose_vt-Filter jeweils die Eigenschaftsabfrage. AVC und HEVC brachen dort mit −12908 und Exit 187 ab. Die frühere Initialisierung allein genügt somit nicht.

Native Gegenprobe in vier frischen Prozessen nach VTPixelTransferSessionCreate, je Codec bei 720p und UHD. Anbieter-ID vor und während der Sitzung identisch, Create 0, Hardwarewert 1. VTSessionCopySupportedPropertyDictionary lieferte Status 0 und laut CFEqual das vollständige identische Dictionary der vorab ausgeführten Anbieterabfrage, einschließlich AverageBitRate (AVC 65, HEVC 64 Schlüssel). Die separate Anbieterabfrage bei belegter Sitzung scheiterte viermal mit −12908. FFmpeg 9.0.2 ruft diese Funktion nach Create ohne wählbare Alternative auf und gibt bei Fehler AVERROR_EXTERNAL zurück. Die Sitzungsabfrage ist für diese Fälle bestätigt. Eine sichere zweite Hardwareinstanz ist weiterhin unbelegt. Kein neuer Treiberpatch.

## 086 · Pixel-Sampler

31.12.2026, RTX 5080, Tahoe 25G450. NM-PIXEL-SAMPLER-VARYLINK (016f1d7e) vererbt die Reflexion der Vertex- und Fragmentfunktionen an die Sampler-Varianten. So kann der Linker die Eingänge auch bei einer Teilmenge der Ausgaben nach Namen zuordnen.

**Übernommene Messungen aus Claudes Übergabebericht** · OpenGL in 288 frischen Prozessen von 40 auf 0 Fehler, im selben Prozess beide Fassungen fehlerfrei. Metal von 6 auf 0 Fehler in 16 Fällen. Original-App mit Testbuild bei Vorschau und Syphon je 115 korrekte, 0 falsche, 7 zu dunkle Bilder. Externer Empfänger 16/16 mit Inhalt. 15 Minuten ohne Absturz, Speicherwachstum bei beiden Fassungen. 30 bisherige Pflichtregressionen bestanden. Die breitere Suite hatte zwei bekannte Fehler mit beiden Ständen (test_fcwarm.py und test_notebook_power_wiring.py).

**Installation** · Seit Buildbasis d987d81e bis 6372a81e nur Dokumentation geändert. Signierten Testbuild direkt übernommen, SHA-256 47f738830d681355abbbd88b541b9f24e7e067c2fc461adf229f2f14b6f720c9. Nur Contents/MacOS/NVMTLDriver weicht von 084 ab. Atomarer Bundle-Tausch, 28 Dateien und Signatur geprüft. Keine Änderung an Kexts, AuxKC, EFI oder App. NMTrust aktiv, weder alter noch neuer Plugin-CDHash in der installierten 16er-Liste. Keine Erweiterung der Vertrauensrechte. Rückweg über das geprüfte vollständige Bundle 084. Laufende Verbraucher neu starten.

**Lokale Nachprüfung** · Portprüfung 33/33, neuer Regressionstest, Portregeln und Boost-Apps bestanden. Die Sandbox lieferte beim Metal-Start keine Bibliothek. Außerhalb der Sandbox ohne Umleitung Metal 16/16 und OpenGL-Fall 140 (RECT, REPLACE) mit maxdiff=0 bestanden. Keine erneute Video-, WindowServer-, Sandbox/XPC-, Neustart- oder Wake-Abnahme.

### Offen · glGetTexImage auf importierter IOSurface

Claude beobachtete auch mit 086 nur etwa eine Zeile beim direkten Auslesen. ProjectMilkSyphon war davon im Test nicht betroffen. Separat mit einem mehrzeiligen Prüfmuster reproduzieren, Pack-Zustand und Zeilenabstand erfassen und alle Zeilen mit Metal-Blit und OpenGL-Zeichnen vergleichen. Abschluss erst bei vollständiger, pixelgenauer Rückgabe. Ursache offen.
