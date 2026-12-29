# Produktivabnahme Custom 3.4.1 · 29. Dezember 2026

Custom 3.4.1 ist der neue stabile Referenzstand für RTX 5080 mit vier Displays auf macOS Tahoe 26.7.1/25G241 und der abgenommenen produktiven OpenCore-EFI 066. Der Auftraggeber bestätigt den erfolgreichen regulären Neustart, sämtliche praktischen Hardwareabnahmen und den vollständigen Erhalt der bisherigen Funktionen und Auswirkungen der Custom-Patches. Bis zum Abschluss wurden keine neuen Fehler oder funktionalen Rückschritte gemeldet. Die Bestätigung gilt für das tatsächlich geprüfte System. Das bestehende XHCI-Sleep/Wake-Problem bleibt ein separater Auftrag.

## Quell- und Binärprovenienz

Der hardwareabgenommene lokale Build stammt aus `f6c387df223cc63164a38f6b66259104bd961363`. Für die Veröffentlichung wurden ausschließlich Commit-Metadaten bereinigt. Der öffentliche Buildquellstand `809a32efbd0cedf2a37cc1a0dfd9bdf3bd316aec` besitzt exakt denselben Git-Baum `c5b7f237c5477997581622d9a3e8e04066eb334c`. Der Build basiert auf dem offiziellen v3.4.1-Tag `f2ca179bedcfb96eeff35aec2947648a434850c2`. Der öffentliche Abnahmetag markiert den quellbaumgleichen Stand. Der ursprüngliche lokale Buildcommit bleibt für die Installationsbelege erhalten. Der stabile Referenzzweig enthält zusätzlich diese administrative Freigabe und das aktualisierte Inventar. 30/30 Pflichtpatches nebst BOOST=apps, 27 Custom-Testprogramme, elf zusätzliche Upstream-Testprogramme und die reproduzierten NVIDIA-Archive wurden erfolgreich geprüft. Die vorausgegangene private authentifizierte AuxKC hatte elf Einträge.

| Komponente | Geladene Version | Geladene Mach-O-UUID |
| --- | --- | --- |
| NVRM | 3.4.1 | `BFF3207D-CFEB-32F4-9910-25BD7FDB85FE` |
| NVAccel | 3.4.1 | `8648856B-69C7-3AD4-A66F-9F765478CEFC` |
| NVRMFB | 3.4.1 | `7FBC28A7-F136-3F26-9816-0E435DB69368` |
| NVRMAGDC | 3.4.1 | `059E615B-FDE1-32F7-8B95-1758F5CEA849` |
| NMXAudio | 1.0.0 | `1737D9F3-C9D8-3D72-ACCF-514C4C18FE48` |

Die unabhängige Laufzeitprüfung bestätigt alle obigen geladenen Versions-/UUID-Paare. NMTrust und NMHDA aus der vorhandenen EFI sind geladen. Die fünf installierten Kext-Executables sowie die gemeinsam gebauten NVMTLDriver- und NVENCVT-Executables stimmen anhand ihrer SHA-256-Werte mit dem Buildbeleg überein. Die aktive AuxKC besitzt unverändert den beim Einbau verifizierten SHA-256-Wert `fca5c9450c8047a26569f7293feeee915c54d8f250065f04759865c532b02895`.

## Einbau und Rückweg

Die Installation über den bewährten authentifizierten Einbaupfad erhielt die bestehende EFI, die übrigen Plattformkomponenten, OCLP-CustoMac-Root-Patches, GPU-Firmware, den bestehenden Einmalstart ohne NullMoth und die vorab geprüfte individuelle Laufzeitkonfiguration. Der vollständige tatsächlich installierte 3.3-Stand wurde auf Basis 066 vor dem Tausch privat gesichert und verifiziert; gesicherte Pakete und Systemartefakte bleiben ausschließlich lokal. Die vorherige Custom-3.3-Referenz `custom/3.3-rtx5080` (`0ddbbb3eeef51e138d0f34ac80ef378b2476de64`) und ihre historischen Abnahmetags und Rückfallpakete bleiben erhalten. Bei einem künftigen Update sind alle zwischenzeitlich akzeptierten Anforderungen erneut einzubeziehen.
