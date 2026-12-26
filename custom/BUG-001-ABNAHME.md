# BUG-001 · Hardwareabnahme und produktive Referenz

BUG-001 ist für den produktiven Custom-3.3-Daily-Driver freigegeben. Die Hardwareabnahme betrifft das signierte Paket aus Quellstand `70c8890c`. Der frühere 3.3-Stand `c02001e8` ist über den Branch `backup/custom-3.3-rtx5080-pre-bug-001` und die vor dem Tausch verifizierte lokale Sicherung rückspielbar. [Entwicklung und Hostbefunde](BUG-001.md)

Die spätere [Sleep-/Wake-/HDA-Abnahme 032](WAKE-ACCEPTANCE-032.md) ergänzt diese historische Abnahme mit einem neuen NVRM/NVRMFB-Paar. BUG-001 und die übrigen Paketkomponenten bleiben Teil der zentralen 3.3-Referenz. Die dort aufgeführten 27 Patch-IDs sind heute verbindlich; die folgende Paketbeschreibung betrifft das ursprünglich geprüfte BUG-001-Paket.

## Hardwareabnahme am 17. Dezember 2026

- Neustart mit aktualisierter AuxKC erfolgreich. Die bisherigen Treiberfunktionen blieben erhalten. Die vier Displays liefen mit 180/60/60/60 Hz.
- IINA und VLC wurden regulär über Finder gestartet. NVENCVT wurde bei H.264 als Hardwaredecoder bestätigt. *Eureka*, S03E07, 13:34–13:40, lief ohne sichtbare Artefakte.
- Die NVDEC-Engine-Zeit betrug 0,59–0,73 ms pro Frame. Ein einzelner NVDEC-Timeout mit Status `-12909` nach 1000 ms wurde ohne beobachtete Auswirkungen protokolliert.
- Langzeitstabilität, XPC-Kaltstart und erweiterte Codec- und Encoder-Tests stehen offen. Die Hardwarefreigabe gilt für den getesteten 3.3-Build.

## Paketstand

- BUG-001 steht als vierzehnter Eintrag im produktiven 3.3-Inventar. 3.3 führt die konfliktfrei angepasste Variante mit Patch-ID `d0abda58384af9d0b5fa78c8553083c1f0096de0`. 3.4.1 verwendet die ursprüngliche Patch-ID `786e50acc7744aaa9d49cef61d36eb7b8213e034`. Der Portierbefehl verlangt BUG-001 für jede Zielversion und legt die Portierung zunächst in einem separaten experimentellen Branch an.
- Der vollständige 3.3-Testbuild verzeichnet 14 bestandene Hosttests, einschließlich Decoder-Auswahl, Blackwell, Klassenprüfung und Sandbox-Delegation. Zwei Vergleiche mit älteren historischen Commits überspringt der Blackwell-Test in diesem Checkout. Der Portierbefehl und die vier Decoder-Hosttests liefen auch auf einem separaten experimentellen 3.4.1-Checkout durch.
- Die fünf Kexts haben dieselben UUIDs, ausführbaren Inhalte und Plists wie im geprüften 3.3-Paket mit `BOOST=apps`. Der Paketvergleich zeigt genau drei geänderte Dateien, den Plugin-Executable, `libnvencvt.dylib` und das erneuerte Signaturverzeichnis mit `CodeResources`. Das Paket enthält 96 geprüfte reguläre Dateien.
- Plugin und Bibliothek sind x86_64 mit Mindestversion macOS 15.0. Das Plugin trägt die Release-Kennung und sucht `NVDecVT_RegisterH264`. Die Bibliothek exportiert diesen Einstieg und ihre vier bisherigen Einstiegspunkte. Ihr Installname ist `@rpath/libnvencvt.dylib`. Die strikte Signaturprüfung des Bundles und der Bibliothek bestand.

## Neu bauen und portieren

Die Eingaben als `mesa.tar.gz`, `ogkm.tar.gz`, `ogd.tar.gz` und zwei SPI-Header in einem privaten Eingabeordner ablegen. Der Build prüft ihre SHA-256-Werte. Die Header-Versionen stammen aus den vorhandenen Release-Skripten.

| Datei | Quelle |
| --- | --- |
| `mesa.tar.gz` | [Mesa-Spiegel, Commit 90a959eb](https://codeload.github.com/chaotic-cx/mesa-mirror/tar.gz/90a959ebba9dbb36f2ea5176091c15d6ebdd0af0) |
| `ogkm.tar.gz` | [NVIDIA, 610.57.04](https://codeload.github.com/NVIDIA/open-gpu-kernel-modules/tar.gz/refs/tags/610.57.04) |
| `ogd.tar.gz` | [NVIDIA Open GPU Docs, Commit 9fdf5c40](https://codeload.github.com/NVIDIA/open-gpu-doc/tar.gz/9fdf5c4062007929d9f4e6cbad9c9771fe61b880) |
| `CMBaseObjectSPI.h`, `VTVideoDecoderSPI.h` | [WebKit-Spiegel, Commit 3bfbc200](https://github.com/WebKit/WebKit/tree/3bfbc200370710495ffa440abdd31b943c83ad7a/Source/ThirdParty/libwebrtc/Source/webrtc/webkit_sdk/WebKit) |

Aus dem Worktree von `custom/3.3-rtx5080` mit absoluten Pfaden für die Argumente.

```sh
python3 -B custom/port.py verify 3.3
python3 -B custom/build.py 3.3 \
  --release "$nullmoth_release_archive" --nvidia-source "$nvidia_620_archive" \
  --bug001-inputs "$pinned_userland_inputs" --out "$private_build_output" \
  --compare-installed
```

Der Ausgabepfad liegt unter `local/` des gemeinsamen Git-Verzeichnisses. Der Build kompiliert das Userland-Paar zusammen, signiert das Bundle und speichert Quellrevision, UUIDs, Hashes, Exportliste und Tests in `receipt.json`. Der frühere 3.4.1-Port ist historisch. Eine künftige Portierung benötigt zuerst einen vollständigen Plan für alle akzeptierten Patches einschließlich 032. Der Port stoppt bei Konflikten, abweichenden Diff-Identitäten oder fehlenden Dispositionen.

Für spätere Releases zusätzlich NVK-Boost-Prüfung, H.264-Gate, App/XPC-Registrierung, Prioritäten und die Lieferkette beider Userland-Dateien abgleichen. Nur bei belegter gleichwertiger Upstream-Implementierung die Disposition auf `upstream` setzen. Der Build prüft dann den offiziellen Binärsatz anhand des derzeit erwarteten Aufruf- und Exportvertrags. Falls Upstream einen gleichwertigen, aber anderen Binärvertrag implementiert, muss diese Prüfung mit einem passenden Test angepasst werden. Die Hardwareabnahme bleibt Teil jeder Freigabe.

## Installation nach Freigabe

1. `receipt.json`, die 96 Paketprüfsummen und die Signatur des Pakets mit dem geplanten Build abgleichen. Die installierte Version, das vollständige bisherige Metal-Bundle, `nvrm610.conf`, die Vertrauensliste und die aktive AuxKC für die Wiederherstellung erfassen und sichern.
2. Den Test auf den 3.3-Userland-Tausch begrenzen. Beide Binärdateien stammen aus demselben signierten, vorbereiteten Bundle. Die Freigabe umfasst die Prüfung der zugehörigen Signatur-/Vertrauenseinträge. Die aktuell installierten Kexts, Boot-Argumente, OpenCore, EFI, Audio und BOOST-Konfiguration bleiben erhalten.
3. Der installierte `NMTrustList.kext` macht den Abgleich der CDHashes und des aktiven NMTrust-Verhaltens erforderlich. Die passende Liste mit dem bestehenden Verfahren aus den signierten Kandidaten erzeugen. Falls für ihre Aktivierung eine AuxKC-Änderung oder ein Neustart erforderlich ist, diesen Schritt vor dem Tausch ausdrücklich freigeben lassen. Das Paket enthält keinen vorgefertigten Ersatz für die aktive Vertrauensliste.
4. Das Bundle root:wheel und ohne Gruppenschreibrecht oder Schreibrecht für andere an seinem Ziel vorbereiten. Plugin und Bibliothek gemeinsam als verifiziertes Bundle übernehmen. Die betroffenen Apps und den delegierenden Decoder-Dienst für den Laufzeittest frisch starten.

## Laufzeittest und Rückweg

Die verifizierte lokale Sicherung liegt unter `/Library/NullMoth/bug001-preinstall-hltdf7x2/backup`. Der vorbereitete Rollback prüft installierte Dateien und Sicherung vor der Wiederherstellung von Bundle, NMTrust-Liste und AuxKC.

```sh
sudo /usr/local/bin/python3 -B /Library/NullMoth/bug001-preinstall-hltdf7x2/activate.py rollback
```

Danach den Mac manuell neu starten.

1. In regulär gestarteten IINA und VLC die dokumentierte H.264-Referenzszene abspielen. Im Protokoll die AVC-Instanz und `decodeFrame` während der Wiedergabe prüfen. Macroblocks, Framefehler und Wiedergabequalität erfassen.
2. Einen delegierenden Client mit frischem `VTDecoderXPCService` prüfen, einschließlich des ersten Wiedergabestarts. HEVC, AV1, explizites Blackwell-AV1-Opt-in und Encoder gegen die Basis vergleichen. 4K180/60/60/60, die vier Audioausgänge und den lesenden Boost-Check erneut verifizieren.
3. Für einen reinen Decoder-Rücktest `NVMTL_NVENCVT=0` im eigenen Einstellungenblock setzen und die jeweiligen Prozesse frisch starten. Das deaktiviert die alternative Registrierung. Die zuvor gesicherte Konfiguration setzt den Schalter zurück.
4. Bei einer Lade-, Wiedergabe- oder Systemregression das komplette vorherige signierte Metal-Bundle und gegebenenfalls die zugehörige Vertrauensliste und AuxKC als zusammenpassenden Stand wiederherstellen. Danach Hashes, Freigabestatus und Anzeige prüfen. Bei Startproblemen steht der bekannte Einmalstart ohne NVIDIA-Treiber zur Verfügung, um die Sicherung zurückzuspielen.
