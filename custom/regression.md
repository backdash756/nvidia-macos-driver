# Technische Referenz für NullMoth 3.3

Vier 4K-Displays auf GB203 (10de:2c02). UltraGear direkt über DisplayPort mit 180 Hz, zwei weitere Zweige über DP-HDMI und der TV über AVR, je 60 Hz. Die letzten bestätigten Namen sind LG ULTRAGEAR, LG ULTRAFINE, HDMI MATRIX und DENON-AVR.

| Kext | Offizieller 3.3-Ausgangsstand | Geladene und reproduzierte Custom-Referenz |
| --- | --- | --- |
| NVRM | `7B01D80D-3770-32C3-BB83-CF871C78E78D` | `2B3A98BB-9EDD-3818-9715-DCA8D3313D55` |
| NVRMFB | `5892338C-F15B-3AE5-9C17-216802745621` | `AC4E2192-989A-3C3B-9D50-906123815416` |
| NVAccel | `E8D701C8-FB9C-3EA2-8BF3-F439DDAE6A76` | `E23AFCBC-FD59-3C86-998C-7D7415666CAF` |
| NMXAudio | `1737D9F3-C9D8-3D72-ACCF-514C4C18FE48` | dieselbe UUID, Gerätebindung über Info.plist |

Die Basen sind `8e5351e1367fa00663312415f3a371cf7aebfa05` und `f2ca179bedcfb96eeff35aec2947648a434850c2`. Zwischen den Tags v3.3 und v3.4.1 gibt es unter `kexts/` keine Änderungen. Die offiziellen Metal- und Encoder-Korrekturen bleiben aus dem 3.4.1-Paket erhalten. Der NVIDIA-Build verwendet 620.70.06. Der Wiederholungsbuild aus einem frischen Archiv hat 1121 RM- und 225 NVKMS-Objekte ohne Kompilierfehler erzeugt.

## H.264-Hardwareabnahme

Der produktive 3.3-Build enthält BUG-001. IINA und VLC dekodierten die Referenzszene ohne sichtbare Artefakte bei 0,59–0,73 ms NVDEC-Engine-Zeit pro Frame. Ein einzelner Timeout (`-12909`, 1000 ms) blieb ohne beobachtete Auswirkung. [Hardwareabnahme und Rückweg](BUG-001-ABNAHME.md)

## Messungen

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

Die öffentliche Referenz archiviert die Quellpatches. Der private Arbeitsindex verweist auf die ursprünglichen Messungen, Buildlogs und vorhandenen Backups. Die gemeinsame Trace-Headerdatei enthält die Vereinigung der in den unabhängig erstellten Kexts verwendeten Event-Nummern. Die produktive Ereigniscodierung blieb gleich. Der GPU-Wartepatch für Ereignis 33 bleibt im Archiv. Die Diagnose arbeitet mit privilegierten Opt-in-Snapshots. Rohdaten können Speicheradressen enthalten und bleiben lokal.
