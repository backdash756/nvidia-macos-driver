# NullMoth für RTX 5080 mit vier Displays

Die verbindliche Entwicklungs- und Produktivreferenz ist seit 31.12.2026 Custom 3.4.1 mit 33 Pflichtpatches auf `custom/3.4.1-rtx5080-stable`. [Abnahme 084](regression.md#084--nvenc-auf-gb203) dokumentiert den NVENC-Fix und die offenen FFmpeg-Grenzen. [Abnahme 083](regression.md#083--hevc-auf-gb203) ergänzt die HEVC-Korrektur im Userland. Der Tag `custom-accepted/3.4.1-066` markiert den zum hardwareabgenommenen Build quellbaumgleichen öffentlichen Referenzstand. [Die Abnahme 066](ABNAHME-3.4.1-066.md) dokumentiert die Freigabe und den Rückweg. Das Projekt **RTX 5080 Custom Patches** integriert hier dokumentiert akzeptierte Ergebnisse anderer Entwicklungsstränge. Die vorherige Custom-3.3-Referenz `custom/3.3-rtx5080` und alle vorhandenen Abnahmetags bleiben erhalten. Die Custom-Anpassungen stehen unter der bestehenden PolyForm Noncommercial License 1.0.0 für nichtkommerzielle Zwecke. Die ursprüngliche Lizenz, der NOTICE und die Lizenzdateien der Drittkomponenten bleiben Bestandteil des Projekts. Release-Pakete, Firmware, lokale Backups, Startsammlungen und Rohtraces liegen außerhalb der Git-Historie.

[IOMMU-Hardwareabnahme](IOMMU-ABNAHME.md) · [Patchinventar](patches.json) · [Mess- und Buildreferenz](regression.md) · [Hardwareabnahme und Build-Nachweise 032](WAKE-ACCEPTANCE-032.md) · [Energieprofil und Telemetrie](boost.md) · [Originalpatches](archive/) · [Diagnosewerkzeuge](diagnostics/)

## Pixel-Sampler bei neuen Releases

[086](regression.md#086--pixel-sampler) ergänzt 084 ausschließlich im Metal-Plugin. Für jeden neuen Stand NM-PIXEL-SAMPLER-VARYLINK übernehmen oder die gleichwertige Lösung mit Codebeleg und Regression im Releaseplan nachweisen. Beim Port die Reflexion beider Shader vor dem Pipelinebau prüfen. Den Upstream-Hash in runtime-settings.json unter sources erhalten und die separat geprüfte Custom-Fassung unter patched_sources eintragen. Danach port.py verify, tools/test_pixel_sampler_varylink.py, OpenGL-Rechtecktextur im frischen Prozess und Metal mit weniger Fragment-Eingängen prüfen. Signatur und aktive Vertrauensliste erneut abgleichen. Der archivierte Plan 3.3 bleibt unverändert.

## HEVC bei neuen Releases

`NM-HEVC-USERD-READBACK` gehört ab 3.4.1 zur Pflichtliste. Der Build akzeptiert nur den geprüften x86_64-Decoder und die erwartete signierte Ausgabe. Bei verändertem Decoder die Reihenfolge von GPPut, Rücklesen und Benachrichtigung neu prüfen. Weder alte Offsets übernehmen noch nur den Hash austauschen. Bei gleichwertigem Upstream-Fix den Nachweis und die Hardwaretests im Release-Plan erfassen. Der archivierte Plan 3.3 bleibt bei 30 Einträgen.

## Erneut bauen

Vorausgesetzt sind ein x86_64-Mac mit dem Tahoe-SDK (Referenz SDK 26.5, Apple clang 21.0.0), Command Line Tools und Python 3.9 oder neuer. Der Referenz-Mac läuft unter Tahoe 26.7.1, Build 25G241. Die offiziellen Archive separat herunterladen und die im Inventar hinterlegten Hashes prüfen. Der Build übernimmt die übrigen Paketkomponenten aus dem offiziellen Archiv und kompiliert für BUG-001 das zusammengehörige Metal-Plugin und die NVENCVT-Bibliothek.

```sh
git switch custom/3.4.1-rtx5080-stable
python3 custom/port.py verify 3.4.1
mkdir -p .git/local
curl -fL -o .git/local/ogkm-620.70.06.tar.gz \
  https://codeload.github.com/NVIDIA/open-gpu-kernel-modules/tar.gz/refs/tags/620.70.06
curl -fL -o .git/local/nullmoth-nvidia-3.4.1.tar.gz \
  https://github.com/nullmoth/nvidia-macos-driver/releases/download/v3.4.1/nullmoth-nvidia-3.4.1.tar.gz
python3 custom/build.py 3.4.1 \
  --release .git/local/nullmoth-nvidia-3.4.1.tar.gz \
  --nvidia-source .git/local/ogkm-620.70.06.tar.gz \
  --bug001-inputs "$pinned_userland_inputs" \
  --out .git/local/build-3.4.1
```

Die gepinnten Eingaben für BUG-001 sind in der Abnahme dokumentiert. Für spätere Versionen ist ein vollständiger neuer Release-Plan mit allen akzeptierten Patch-IDs und expliziter Prüfung der Fortgeltung erforderlich. Ein vorhandener OGKM-Baum kann mit `--ogkm` wiederverwendet werden, wenn beide Archiv-Hashes mit der dokumentierten Baugrundlage übereinstimmen. `--compare-installed` vergleicht die vier angepassten Kernel-Binärdateien ohne Signatur sowie das offizielle NVRMAGDC, die semantischen Plists und die unveränderte aktive Startsammlung sowie Boot-Argumente über Vorher-/Nachher-Hashes. Das Protokoll und das Paket entstehen unter `.git/local/`. Nach einer fehlgeschlagenen Vorbereitung ist ein neuer Ausgabepfad erforderlich.

Das Verfahren übernimmt die drei kompilierten Kext-Binärdateien sowie die gezielte NMXAudio-Plist-Änderung. Der OS-Selektor erhält dieselbe NVAccel-Binärdatei im Tahoe-Slot. Seit der IOMMU-Integration werden zusätzlich NVAccel für macOS 15 und NMIntelFB kompatibel aus dem gleichen Quellstand neu gebaut. Die NVRM-Personality enthält die geprüfte Mapper-Option. Die neue Paketdateiliste wird vollständig mit SHA-256 geprüft. Das Versions- und Abhängigkeitsmodell stammt aus dessen Plists. Relevante Mach-O-UUIDs, der Encoder-Installname, die geprüften Git-Commits, Einzeltests und Dateihashes stehen in `receipt.json`. Das Paket ist zur lokalen Prüfung vorbereitet. Der Buildbefehl schreibt ausschließlich in den privaten Ausgabeordner.

## Checkliste für eine neue Version

1. Offiziellen Tag vom Remote `upstream` holen. Den aufgelösten Commit, die offiziellen Archiv-SHA-256 und die erforderliche NVIDIA-Version im neuen Release-Eintrag festhalten. Quellbäume zwischen den offiziellen Tags vergleichen.
2. Jede ID unter `patches` vollständig in `releases.<Version>.patches` aufnehmen. Für unveränderte Patches `applied` wählen. Für `adapted` den separaten geprüften Port-Commit, seine stabile Patch-ID, Evidenz, Tests und die geprüften Dateihashes angeben. Für `upstream` den enthaltenen Upstream-Commit, eine konkrete gleichwertige Implementierung, ihre Dateihashes und explizite Regressionstests angeben. Versionen mit neuem Code oder neuen Plists brauchen eine Codeprüfung der geänderten Dateien und neue Hashes. Ein leerer oder konfliktbehafteter Cherry-Pick gilt als unvollständig.
3. Die NVK-Boost-Policy, ihren Dateiparser und die Konfigurationsübernahme im ausgelieferten Installer prüfen. In [runtime-settings.json](runtime-settings.json) den neuen Release-Eintrag mit den geprüften Quell- und Pakethashes ergänzen. Fehlende Einträge oder abweichende Hashes stoppen Port bzw. Paketbau. Vorgehen und A/B-Referenz stehen unter [Energieprofil](boost.md).
4. Den geprüften Plan im Referenzzweig festschreiben und von einem sauberen stabilen 3.4.1-Referenzbranch `python3 custom/port.py port <Version>` ausführen. Die funktionalen Commits werden einzeln übertragen. Die 13 historischen Wake-Commits werden über ihre expliziten Referenz-Commits und stabilen Patch-IDs zugeordnet; Cherry-Picks behalten diese Herkunft. Jeder fehlende Patchentscheid stoppt den Port vor der Branch-Erstellung. Die Ausgabe des Verify-Schritts führt die konkrete Umsetzung jeder ID auf. Nach einem Konflikt den angefangenen Branch untersuchen und erst mit geprüftem Plan neu ansetzen.
5. Signatur-, Plist-, Surface-Lifetime-, Audio-, Flip-, Family-Wake-, Display-Power-, ReBAR-, HDA-MSI- und Portierlogik-Tests über `custom/build.py` ausführen. NVIDIA-Patches werden beim frischen Build mit Fuzz 0 verifiziert. Die Verifikation bricht bei unvollständiger Patchliste, veränderten Commit- und Dateifingerprints, veraltetem Audio-Profil oder fehlgeschlagenen Tests ab. `receipt.json` entsteht erst nach Erfolg.
6. Die Ausgabe mit dem letzten Referenzbuild vergleichen. Offizielle Änderungen an Metal und Encoder über Paket-/Binärfingerprints und Installnamen prüfen. Mit `sudo python3 custom/preflight.py <privater-buildordner>` eine separate Kernel Collection in den privaten Ausgabeordner schreiben. Die Eingabekopien brauchen root:wheel. Das Ergebnis und eventuell verbliebene Unterschiede im privaten Buildordner protokollieren. Preflight verlangt einen Build-Receipt mit vollständiger aktueller Patchzuordnung und allen erforderlichen Regressionstests. Historische Receipts bleiben als Nachweise ihres ursprünglichen Stands erhalten.
7. Erst mit separater Installationsfreigabe eine Backuplessung des aktiven Stands und den eigentlichen Einbau planen. Danach den lesenden Boost-Check aus [Energieprofil](boost.md) ausführen und am Mac vier 4K-Modi bei 180/60/60/60 Hz, alle vier Audio-Endpunkte mitsamt tatsächlicher Wiedergabe, die Startwerte, Renderlast, Cursor/Fensterbewegung und längere Wiederholungsdauer testen. Die Beobachtung mit zwei, drei und vier aktiven Heads erfassen. Hardwarebestätigung und Langzeitergebnis getrennt vom Build dokumentieren.

Die Upstream-Korrektur für Hardware-YUV420 wird im aktuellen 3.4.1-Plan über den Originalpatch und den NVIDIA-Patchkettentest abgedeckt. Das ursprüngliche GPU-Warte-Experiment ist als Patch archiviert und bleibt aus dem Build.

## H.264-Fix für GB203

Hardwarefreigabe, Build, Portierung und Rückweg stehen unter [BUG-001-Abnahme](BUG-001-ABNAHME.md).
