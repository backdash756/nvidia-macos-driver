# NullMoth für RTX 5080 mit vier Displays

Die Referenz ist der lokal installierte und am Viermonitor-System getestete Custom-Stand 3.3 mit BUG-001. `custom/3.4.1-rtx5080` hält den bisherigen 3.4.1-Referenzstand. Der separate 3.4.1-Port mit BUG-001 beruht auf dem offiziellen Tag v3.4.1. Die ursprüngliche Lizenz, der NOTICE und die Lizenzdateien bleiben Bestandteil des Projekts. Release-Pakete, Firmware, lokale Backups, Startsammlungen und Rohtraces liegen außerhalb der Git-Historie.

[Patchinventar](patches.json) · [Mess- und Buildreferenz](regression.md) · [Energieprofil und Telemetrie](boost.md) · [Originalpatches](archive/) · [Diagnosewerkzeuge](diagnostics/)

## Erneut bauen

Vorausgesetzt sind ein x86_64-Mac mit dem Tahoe-SDK (Referenz SDK 26.5, Apple clang 21.0.0), Command Line Tools und Python 3.9 oder neuer. Der Referenz-Mac läuft unter Tahoe 26.7.1, Build 25G241. Die offiziellen Archive separat herunterladen und die im Inventar hinterlegten Hashes prüfen. Der Build übernimmt die übrigen Paketkomponenten aus dem offiziellen Archiv und kompiliert für BUG-001 das zusammengehörige Metal-Plugin und die NVENCVT-Bibliothek.

```sh
git switch custom/3.3-rtx5080
python3 custom/port.py verify 3.3
mkdir -p .git/local
curl -fL -o .git/local/ogkm-620.70.06.tar.gz \
  https://codeload.github.com/NVIDIA/open-gpu-kernel-modules/tar.gz/refs/tags/620.70.06
curl -fL -o .git/local/nullmoth-nvidia-3.3.tar.gz \
  https://github.com/nullmoth/nvidia-macos-driver/releases/download/v3.3/nullmoth-nvidia-3.3.tar.gz
python3 custom/build.py 3.3 \
  --release .git/local/nullmoth-nvidia-3.3.tar.gz \
  --nvidia-source .git/local/ogkm-620.70.06.tar.gz \
  --bug001-inputs "$pinned_userland_inputs" \
  --out .git/local/build-3.3
```

Die gepinnten Eingaben für BUG-001 sind in der Abnahme dokumentiert. Für den 3.4.1-Port mit BUG-001 den experimentellen Portierungsbranch und das offizielle 3.4.1-Archiv verwenden. Ein vorhandener OGKM-Baum kann mit `--ogkm` wiederverwendet werden, wenn beide Archiv-Hashes mit der dokumentierten Baugrundlage übereinstimmen. `--compare-installed` vergleicht die vier angepassten Kernel-Binärdateien ohne Signatur sowie das offizielle NVRMAGDC, die semantischen Plists und die unveränderte aktive Startsammlung sowie Boot-Argumente über Vorher-/Nachher-Hashes. Das Protokoll und das Paket entstehen unter `.git/local/`. Nach einer fehlgeschlagenen Vorbereitung ist ein neuer Ausgabepfad erforderlich.

Das Verfahren übernimmt die drei kompilierten Kext-Binärdateien sowie die gezielte NMXAudio-Plist-Änderung. Der OS-Selektor erhält dieselbe NVAccel-Binärdatei im Tahoe-Slot. Die Version für macOS 15 bleibt offiziell. Die neue Paketdateiliste wird vollständig mit SHA-256 geprüft. Das Versions- und Abhängigkeitsmodell stammt aus dessen Plists. Relevante Mach-O-UUIDs, der Encoder-Installname, die geprüften Git-Commits, Einzeltests und Dateihashes stehen in `receipt.json`. Das Paket ist zur lokalen Prüfung vorbereitet. Der Buildbefehl schreibt ausschließlich in den privaten Ausgabeordner.

## Checkliste für eine neue Version

1. Offiziellen Tag vom Remote `upstream` holen. Den aufgelösten Commit, die offiziellen Archiv-SHA-256 und die erforderliche NVIDIA-Version im neuen Release-Eintrag festhalten. Quellbäume zwischen den offiziellen Tags vergleichen.
2. Jede ID unter `patches` vollständig in `releases.<Version>.patches` aufnehmen. Für unveränderte Patches `applied` wählen. Für `adapted` den separaten geprüften Port-Commit, seine stabile Patch-ID, Evidenz, Tests und die geprüften Dateihashes angeben. Für `upstream` den enthaltenen Upstream-Commit, eine konkrete gleichwertige Implementierung, ihre Dateihashes und explizite Regressionstests angeben. Versionen mit neuem Code oder neuen Plists brauchen eine Codeprüfung der geänderten Dateien und neue Hashes. Ein leerer oder konfliktbehafteter Cherry-Pick gilt als unvollständig.
3. Die NVK-Boost-Policy, ihren Dateiparser und die Konfigurationsübernahme im ausgelieferten Installer prüfen. In [runtime-settings.json](runtime-settings.json) den neuen Release-Eintrag mit den geprüften Quell- und Pakethashes ergänzen. Fehlende Einträge oder abweichende Hashes stoppen Port bzw. Paketbau. Vorgehen und A/B-Referenz stehen unter [Energieprofil](boost.md).
4. Den geprüften Plan im Referenzzweig festschreiben und von einem sauberen 3.3-Referenzbranch `python3 custom/port.py port <Version>` ausführen. Die funktionalen Commits werden einzeln übertragen, dann folgt das Verfahren selbst. Die Ausgabe des Verify-Schritts führt die konkrete Umsetzung jeder ID auf. Nach einem Konflikt den angefangenen Branch untersuchen und erst mit geprüftem Plan neu ansetzen.
5. Signatur-, Plist-, Surface-Lifetime-, Audio- und Flip-Tests über `custom/build.py` ausführen. NVIDIA-Patches werden beim frischen Build mit Fuzz 0 verifiziert. Die Verifikation bricht bei unvollständiger Patchliste, veränderten Commit- und Dateifingerprints, veraltetem Audio-Profil oder fehlgeschlagenen Tests ab. `receipt.json` entsteht erst nach Erfolg.
6. Die Ausgabe mit dem letzten Referenzbuild vergleichen. Offizielle Änderungen an Metal und Encoder über Paket-/Binärfingerprints und Installnamen prüfen. Mit `sudo python3 custom/preflight.py .git/local/build-3.4.1` eine separate Kernel Collection in den privaten Ausgabeordner schreiben. Die Eingabekopien brauchen root:wheel. Das Ergebnis und eventuell verbliebene Unterschiede im privaten Buildordner protokollieren.
7. Erst mit separater Installationsfreigabe eine Backuplessung des aktiven Stands und den eigentlichen Einbau planen. Danach den lesenden Boost-Check aus [Energieprofil](boost.md) ausführen und am Mac vier 4K-Modi bei 180/60/60/60 Hz, alle vier Audio-Endpunkte mitsamt tatsächlicher Wiedergabe, die Startwerte, Renderlast, Cursor/Fensterbewegung und längere Wiederholungsdauer testen. Die Beobachtung mit zwei, drei und vier aktiven Heads erfassen. Hardwarebestätigung und Langzeitergebnis getrennt vom Build dokumentieren.

Die Upstream-Korrektur für Hardware-YUV420 wird in beiden aktuellen Plänen über den Originalpatch und den NVIDIA-Patchkettentest abgedeckt. Das ursprüngliche GPU-Warte-Experiment ist als Patch archiviert und bleibt aus dem Build.

## H.264-Fix für GB203

Hardwarefreigabe, Build, Portierung und Rückweg stehen unter [BUG-001-Abnahme](BUG-001-ABNAHME.md).
