# Custom 3.3 – verbindliche Referenz und Abnahme 032

Das Projekt **RTX 5080 Custom Patches** verwaltet alle NullMoth-Custom-Änderungen auf `custom/3.3-rtx5080`. v3.3 bleibt Entwicklungsbasis. Der Quellstand `81e7ce778180520a097d4f1a3fcb7cb1f7fc36db` ist der ursprünglich hardwareabgenommene Stand unter `wake-accepted/3.3-four-head-032`. `custom-accepted/3.3-consolidated-032` kennzeichnet die nachfolgende rein administrative Konsolidierung ohne neue Treiberänderungen. Die ursprüngliche Historie einschließlich Single-Head-Tag 029 bleibt erhalten.

## Abnahme und Bestand

Die 13 Wake-/HDA-Commits ab `23bc3f68` bilden gemeinsam den abgenommenen Gesamtstand. Diagnostik-Commits sind Bestandteil des Gesamtstands, ohne eine separate Einzelabnahme zu implizieren. Die Zuordnung zu den stabilen Patch-IDs, Abhängigkeiten, Dateihashes und Regressionstests steht in [patches.json](patches.json). Die ursprünglichen 14 Einträge einschließlich BUG-001 bleiben verpflichtend; BOOST=apps wird separat in [runtime-settings.json](runtime-settings.json) abgesichert.

Am 24. Dezember 2026 wurden NVRM und NVRMFB gemeinsam aus 032 gebaut und installiert. Das vorhandene Installationsprotokoll bestätigt die AuxKC mit beiden erwarteten Bundle-UUIDs und zehn unveränderten weiteren Einträgen. Der Vier-Monitor-Wake benötigte 2,275 s. Der Wiederholungsnachweis umfasst zwei Wake-Zyklen derselben Sitzung (2,259 s und 2,275 s), HDA-Power-Ack 463/464 ms, Mode-/Surface-Commits und Family-Wake auf allen vier Heads sowie gültige automatische Audiozuordnungen. Die native Controller-Post-Power-Prüfung korrigierte die inzwischen umprogrammierte MSI-Route. Die Langzeitstabilität bleibt offen. Der separate Hotplug-Kandidat `4d2bdad71953e2665b741b99eff138866f6d90f3` wurde lokal gebaut und geprüft, aber nicht installiert. USB-, EFI- und separate IOMMU-Entwicklung sind eigenständige Projekte.

Die historischen Abnahmen 032–035, Buildlogs und Ladeprotokolle werden im lokalen Hardwareprojekt unter `SLEEP-WAKE/NULLMOTH-HDA-MSI-032.md`, `SLEEP-WAKE/FOUR-HEAD-USB-WAKE-033.md`, `SLEEP-WAKE/USB-XHCI-COMPARISON-034.md` und `SLEEP-WAKE/FOUR-HEAD-REPEATABILITY-035.md` aufbewahrt. Rohdaten, private Pfade und Binärpakete werden nicht veröffentlicht.

## Binärprovenienz

| Komponente | UUID | SHA-256 des aufbewahrten Executables |
| --- | --- | --- |
| NVRM (032) | `BC930DBC-1440-37F0-9397-71271F0A3D0D` | `90afde3a3d62456c44b1a09736f0b0db65b5432395e3d4a045c0f41f0f79b04f` |
| NVRMFB (032) | `7FBC28A7-F136-3F26-9816-0E435DB69368` | `c04a5173b7adce13d1093dffd425a173c180564b92df876e4ef60adc0c978c7a` |
| NVAccel (BUG-001-Paket) | `E23AFCBC-FD59-3C86-998C-7D7415666CAF` | `cf787b3bc63f8a3b24405964f6e7f2e168b04b6cc3cd8850b669e38ef81c031d` |
| NMXAudio (BUG-001-Paket) | `1737D9F3-C9D8-3D72-ACCF-514C4C18FE48` | `68fb3ccaceeee61cbf0ec0faf0a3222bb0e17a313edc0b15f11d0701bec33066` |
| NVRMAGDC (BUG-001-Paket) | `059E615B-FDE1-32F7-8B95-1758F5CEA849` | `50cbf34d39d0ebbf7f297db8e08d886fda68782abf7ce898cfe62b6ac0decf3a` |
| NVMTLDriver (BUG-001-Paket) | – | `176a24b7b53aecbdca3f7f299fa57d527d4107f308e773857cb902f762e54086` |
| libnvencvt.dylib (BUG-001-Paket) | – | `d68a62851c3d2ebb40975377d4ea4d9788339d20a56f574e5c1093b1b81f790e` |

Die jüngeren 032-Executables sind anhand des erhaltenen Paar-Payloads gehasht, die übrigen Werte stammen aus dem vorhandenen BUG-001-Receipt (`70c8890cbb33c77ea29c06ca2830231acf3538c2`, `.git/local/bug-001-3.3/receipt.json`). Frühere Build-Receipts bleiben gültige Nachweise ihrer jeweiligen Paketstände. Der Paarbuild 032 belegt die beiden späteren Treiber, nicht einen neuen vollständigen Paketbuild. Ein vollständiger Wiederholungsbuild des konsolidierten Gesamtpakets wurde im Zuge dieser administrativen Übernahme nicht durchgeführt. Die Quelle der NVIDIA-Archive und die geprüften Eingabehashes stehen im Inventar; das Verfahren ist in [README.md](README.md) und [BUG-001-ABNAHME.md](BUG-001-ABNAHME.md) beschrieben.

## Künftige Updates

Vor jedem Port müssen sämtliche 27 akzeptierten Inventareinträge eine konkrete Release-Disposition haben. Unveränderte Patches benötigen passende Patch-IDs und Dateihashes, Anpassungen ihre geprüften Commits und Tests, Upstream-Ablösungen einen enthaltenen Upstream-Commit und gleichwertige nachgewiesene Implementierung. Eine unvollständige Zielversion wird vor Branch-Erstellung abgewiesen. `custom/build.py` führt den vollständigen geprüften Hosttestplan einschließlich HDA-MSI-C++-Test aus und verzeichnet die Einzelergebnisse. `custom/preflight.py` verlangt einen zum aktuellen geprüften Patchplan passenden Receipt einschließlich Tests. Neue Hardwareabnahmen gelten jeweils für die getesteten Binärdateien; bestehende Abnahmetags werden nicht verschoben.
