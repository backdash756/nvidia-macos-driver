# NullMoth 3.4.1 Custom – Integration Stand U

Stand 02.01.2027, lokale Entwicklung. Verbindliche Quelle: `UEBERGABE_CODEX/UEBERGABE.md` vom 01.01.2027.

## Quellen- und Git-Abgleich

| Prüfung | Ergebnis |
|---|---|
| Zentraler Checkout | `update-3.4.1-private/candidate` (eigenes Git-Repository) |
| Ausgangspunkt | `3dbbec38503886232778369a658c9d61fdf9330b`, identisch mit lokalem Stable und origin-Tracking-Ref |
| Übergabe SHA-256 | 454/454 Einträge bestanden |
| Teststand SHA-256 | 88/88 Einträge der älteren Teilliste bestanden |
| Git-Bundle | überprüft, Voraussetzung und maßgeblicher Branch stimmen |
| Worktree `alt/wt_o` | sauber, HEAD `153a76cf44a43947bb585b75e653f5438c433c9f`, Baum `a770c1ec52f7d31bea70679be4f67597ef756bc9` |
| `git am` | 40/40 konfliktfrei, derselbe Baum; eine bestehende Whitespace-Warnung |
| Patch-ID + Dateiliste | alle 40 mit Vorschlags-JSON identisch |
| Diagnosebranch | `diagnostic/3.4.1-stand-u-0027`, vollständige angewandte Serie (Baum wie Bundle) |
| Entwicklungsbranch | `development/3.4.1-stand-u`, 39 Patches (38 Stand-U-Funktionspatches + 0039 Tests), 33 alte Pflichtpatches zusammen 72 Dispositionen |

Die Commit-SHAs des lokalen `git am` unterscheiden sich aufgrund des Committer-Metadatums. Die Patch-IDs und der Baum sind identisch. 0027 wurde aus dem Entwicklungsbranch herausrebasiert. Die 39 verbleibenden Patch-IDs und Dateilisten stimmen nach dem Rebase ebenfalls. `claude/teststand-e-j` und G wurden nicht integriert. Rust/NVK bleiben Roadmap.

## Zuschnitt und Sicherheitsprüfungen

- Das Inventar enthält die tatsächlichen Commit-IDs der 39 Patches sowie finale Dateidigestwerte aller 72 Dispositionen. Für 0023 ist 0024 als Abhängigkeit vorangestellt, entsprechend der Binärkette. Die Commit-Reihenfolge der übernommenen Patches bleibt erhalten. Der archivierte 3.3-Plan behält seinen bisherigen Umfang.
- `custom/video_chain.py` führt die neun releasegebundenen Binärschritte aus (zwei bestehende und sieben neue). Jeder Transform prüft Eingangs- und Ausgangshash; der Preflight verifiziert die endgültigen fünf Provider sowie unabhängige Kopien .2/.3 und deren Signaturen. Ein neuer Upstream-Dylib-Hash stoppt den Build.
- BUG-001 bleibt verbindlich. Der gemeinsame Neubau von Plugin und Decoder erfolgt nach Bearbeitung der geschlossenen Provider mit den fünf SHA-geprüften Buildinputs. Nach der finalen Signierung werden CDHashes erfasst. Der bestehende Installer baut die vollständige NMTrust-Liste am tatsächlich installierten Dateisatz auf.
- `custom/stand-u/identity.json` enthält die abgenommenen Referenzhashes und die zwei akzeptierten Sensor-Bindungen. `custom/stand_u.py` verweigert ein abweichendes NVRM beziehungsweise einen fremden Sensor; der geprüfte Begleiter wird nur privat unter `efi-companion` abgelegt. Der Sensor-Patch und sein Host-Test liegen unter `custom/stand-u/sensor`. Der Sensor-Quellbasis-Commit ist `e3606abe9c22d5c4914bfc63e94d125570dac495`.
- Preflight verifiziert den Build-Commit, die Patchdispositionen, Regressionstests, Paketmanifest, Kext-Identitäten, BUG-001-Paar, Endzustände der Provider, Sensor und CDHashes. `--verify-only` führt diese Prüfung ohne Administratorrechte aus. Die Erstellung eines alternativen AuxKC bleibt ein gesonderter Schritt mit bestehender root-Anforderung.
- Beide historischen NVRM-Bindungen wurden auf den tatsächlichen Binärbildern mit dem übergebenen Host-Test geprüft. Alle neun Mutationstests wurden erkannt. Für eine neue NVRM-Fassung müssen ABI und Signaturen erneut geprüft, Tabellen regeneriert, Sensor kompiliert und Bindungstest samt Rückfallbild wiederholt werden.

## Reproduktion

Vom Repository-Root ausführen. Die gezeigten Variablen müssen auf die SHA-geprüften lokalen Release-, OGKM-, BUG-001- und Sensor-Eingaben verweisen. Die Ausgabe muss neu und unter `.git/local/` liegen.

```bash
python3 -B custom/port.py verify 3.4.1
python3 -B custom/build.py 3.4.1 \
  --release "$reviewed_release_archive" \
  --ogkm "$reviewed_ogkm" \
  --bug001-inputs "$pinned_userland_inputs" \
  --sensor-kext "$reviewed_sensor_kext" \
  --out .git/local/stand-u-repro
python3 -B custom/preflight.py --verify-only .git/local/stand-u-repro
```

Der verwendete RM-Archivhash ist `69188e6881928c9baf258ce50de9074a7329ea4969e4792f6b8dafb094bbe677`, der NVKMS-Archivhash `726063c609034caae51ac26326bd1981cd04565349977687216fde61fcf7a146`. Das ist das Archivpaar aus Claudes tatsächlich verwendetem `gb203-enc-341`, im Gegensatz zum älteren 030-Archivpaar. Die Release- und NVIDIA-Quellarchive sind im zentralen Inventar festgelegt. Für den Source-Build ist `--nvidia-source "$reviewed_nvidia_source"` statt `--ogkm` verfügbar; bei anderem NVRM-Binärhash greift der Sensor-Schutz.

Der VideoToolbox-Sandbox-Test benötigt eine native macOS-Sitzung, die `sandbox-exec` starten darf. Er scheitert unter der zusätzlichen Codex-Tool-Sandbox, besteht nativ. Der NVIDIA-Header-Test wird jetzt aus dem geprüften OGD-Archiv versorgt. Der Hosttest für den Accelerator-Lock erhielt seinen Include-Pfad. Eine vorhandene Nullable-Annotation am NULL-Deallocator-Argument wurde ergänzt, um die bestehende Null-Warnungsgrenze zu erfüllen. Die erzeugten Plugin-Binaries sind dabei bitgleich mit Stand U.

## Auswahl bei zukünftigen offiziellen Releases

Jedes neue Release braucht einen eigenen Plan in `custom/patches.json` und eine Boost-Portprüfung. Nachweis durch Upstream-Commit, Code-/Binärvergleich, Regressionstest und erforderliche Hardwareabnahme. Eine Patch-ID darf erst als `upstream` eingestuft werden, wenn ihr Verhalten belegt ist. Ein Konflikt oder neuer Hash erzwingt `adapted` mit eigener Patch-ID und Dateihashes. Der bestehende `port.py`-Workflow berücksichtigt die Abhängigkeiten und prüft die Dispositionen vor dem Build.

| Bereich | Entfallkriterien / Abhängigkeit |
|---|---|
| 0001–0012 (Anzeige, Page-off, Sperren, Recovery) | Upstream liefert dieselbe per-head-Isolation, Fehlererholung, Moduslisten- und IOVA-Lebensdauer mit korrekten Lock-Grenzen. Hotplug, vier Displays, DENON, Partybetrieb, Schlaf/Wake und DMA-Regressionen erneut prüfen. 0003–0005 haben bislang keinen positiven Wirksamkeitsnachweis; Diagnose/Reproduktion ist nötig. |
| 0013, 0017, 0025, 0028 | Übergangsregeln für AIR. Bei einem neuen Übersetzer einzeln über Shader-Matrix, SIMD/Quad/Atomic und Genauigkeitstests ablösen. 0028 erfordert noch FMA/NoContraction und Vergleich der genauen Funktionen. 0026 entbehrlich, wenn die Ablehnungen/Verweigerungslatenz beseitigt ist. |
| 0014, 0018, 0038, 0015, 0022, 0023 | Offizielle GL-Present-/Attribut-Korrekturen und VT-Raten-, Abfrage- und Mehrsitzungsfähigkeiten müssen in frischen Prozessen unter macOS geprüft werden. Private CoreMedia-Tabellen nach macOS-Update erneut bewerten. |
| 0016, 0019, 0020, 0024, 0030, 0035 und alte USERD-Pflichtpatches | Geschlossene Provider auf korrekte USERD-Ordnung, Zero-Fill, DPB, FD-Detach, lokale Parserzustände und Größenablehnung analysieren. Vergleich mit exakter neuer Binärfassung plus Parallelitäts-/Bitgleichheitstests. 0023-Kopien erst bei offiziell echten mehreren Sitzungen ersetzen. |
| BUG-001, 0021, 0031, 0032, 0036 | BUG-001 erst entbehrlich, wenn regulärer Decoder alle in Übergabe §5 dokumentierten Sonderfälle inklusive AVC3, Interlace, eigene Skalierungslisten, Graustufen, voller Wertebereich und Laufzeitfallback nachweislich beherrscht. 0032 hängt selbst am BUG-001-Ziel. |
| 0029, 0033, 0034, 0037, 0040 | Offizielle GB203-Codec-Fähigkeiten mit Bitgleichheit, Rang/Registrierung, Größenwechsel und Fehlerfällen prüfen. VP9/AV1 bleiben experimentell und standardmäßig aus; HEVC-RExt standardmäßig aktiv. |
| 33 Pflichtpatches | Bei Upstream-Updates weiterhin vollständig disponieren. 4K180/YUV420, Pixel-Sampler, HOME/Cache/Flip, ELD, Wake/MSI und IOMMU/Audio bleiben hardwarekritisch; frühere Hardwareabnahmen der durch Stand U mitgeänderten Pfade erneut durchführen. |
| 0027 | Diagnose separat für den nächsten >100-ms-Wartefall; alleiniger neuer NVAccel-Bau, eigenes Review und Abnahme. Keine Übernahme in die akzeptierte U-Basis. |
| Rust A–F/NVK G | Nur Roadmap, sieben Vorschläge ungebaut. Rust-/LLVM-/Mesa-Toolchain und vorgeschriebene Kartentests fehlen. Erst nach Freigabe und Hardwaretest die entsprechenden AIR-Regeln einzeln entfernen. |

Die negative QuickTime/XPC-Untersuchung und alle verworfenen Wege aus §12 bleiben abgeschlossen.

## Abgleich mit dem akzeptierten Stand und produktiver Zustand

Die 13 Referenzdateien aus der Übergabe sowie die vier Encoderkopien und NMXAudio stimmen bytegenau mit dem privat reproduzierten Build überein. Das Sensor-Bündel stimmt in allen drei Dateien mit der geprüften Referenz überein. Der privilegierte private Preflight veränderte die aktive AuxKC nicht.

Die aktive NMTrustList im Messstand enthält den neuen Plugin-CDHash noch nicht. Die private Vorschau wurde aus den neuen Signaturen erzeugt; eine Installation ist nicht Teil der Integration. Der frühere EFI-Manifestvergleich weist bereits vorhandene Unterschiede auf, die unabhängig vom NullMoth-Patchstand zu betrachten sind. Die vollständigen Gerätepfade, EFI-Deltas und Rohprotokolle verbleiben im privaten lokalen Integrationsbericht.

## Build- und Preflight-Nachweis

| Prüfung | Resultat |
|---|---|
| Quellcommit | `eef8d2ed8de1ad0480c201980841758f246619c3`, sauberer Entwicklungsbranch |
| 72 Patchdispositionen | bestanden |
| 60 vorgeschriebene Regressionstests | bestanden, einschließlich Parser mit gepinnten OGD-Headers (jeweils 0 Fehlschläge) |
| Signierung | Plugin und libnvencvt ohne Compilerwarnungen, strikte Signaturprüfung bestanden |
| Build-Ausgabe | `.git/local/stand-u-integration-3` |
| Manifest | 102 Paketdateien, SHA-256 und Vollständigkeit bestanden |
| Unprivilegierter Preflight | bestanden |
| 13 Referenzdateien | 13/13 bitgleich zum abgenommenen U und zum aktuell lesbaren System |
| Weitere Binärvergleiche | NMXAudio und alle vier separaten Encoderkopien stimmen ebenfalls mit dem aktuell lesbaren System überein |
| SMCNvidiaGPU | alle drei Dateien des Begleitkexts bitgleich, sowohl USB als auch MP510 |
| Vertrauensliste | 18 Plugin-Datei-CDHashes im Buildreceipt, private Vorschau mit 20 Paket-CDHashes inklusive Vulkan-Dylibs erzeugt und plist-geprüft. Der Installer generiert die tatsächliche vollständige Liste neu einschließlich systemabhängig kopierter Bibliotheken. |
| Privilegierter AuxKC-Preflight | bestanden am 02.01.2027 nach Nutzerfreigabe; private Collection, aktive Systemfingerprints unverändert. |
| SDK/OS | SDK 26.5, macOS 26.7.5 (25G450) |

Der ältere allgemeine Projekttest 252/267 mit 15 bekannten Basisfehlern stammt aus der Übergabe. Der offizielle vollständige Host-Runner wurde nach der Nutzerfreigabe erneut ausgeführt und um einzeln ausführbare Tests ergänzt (siehe Nachtrag unten). Die bestehende Referenzpolicy und alle im Buildplan erforderlichen Tests sind bestanden. Die drei bekannten IOP-Flip-Testabdeckungsprobleme sowie der unvollständige sysctl-Allowlist-Test sind im Handoff dokumentiert und bleiben Nacharbeit; die Änderungen an den Pflichtpfaden brauchen weiterhin Hardware-/Wake-/Party-/Langzeitabnahme.

**Dateiüberschneidung:** 21 der 33 Pflichtpatches teilen mindestens eine geänderte Datei mit der Integration (inklusive Build-/Preflight-Tooling). Das ist eine Dateiüberschneidung, aus der keine 21 semantischen Konflikte folgen. Betroffen sind NM-ELD, NM-HOME, NM-VBLANK-TRACE, NM-READY, NM-CONTENDED, NM-DEFAULTS, NM-CACHE16, NM-GATE-TRACE, NM-MULTIHEAD, BUG-001, NM-WAKE-ACK-TRACE, NM-WAKE-NOTIFIER-TRACE, NM-WAKE-FAMILY, NM-WAKE-CODEC, NM-HDA-TRANSPORT-TRACE, NM-HDA-MSI-SNAPSHOT, NM-HDA-MSI-NATIVE-PM, NM-IOMMU-DMA, NM-HEVC-USERD-READBACK, NM-NVENC-USERD-READBACK und NM-PIXEL-SAMPLER-VARYLINK. Die ursprünglichen Patchidentitäten sind erhalten; die erwarteten Dateihashes sind auf den integrierten Stand gebracht. Die bekannten elf Zeilen aus vier Pflichtpatches (Übergabe §4) müssen bei erneuter Hardwareabnahme ausdrücklich berücksichtigt werden.

## Nachtrag – privilegierter AuxKC-Preflight und vollständige Host-Projekttests

02.01.2027, derselbe unveränderte Quellcommit `eef8d2ed8de1ad0480c201980841758f246619c3`.

### Privater AuxKC

Nach Freigabe und macOS-Administrator-Authentifizierung lief `custom/preflight.py .git/local/stand-u-integration-3` erfolgreich. Die fünf Kandidaten-Kexts wurden ausschließlich in den privaten Ordner `collection-input` kopiert und dort root:wheel gesetzt. `kmutil create` erzeugte nur `test-aux.kc`. Der Inspektionsvergleich aller erwarteten Kext-Identitäten und die Vorher-/Nachher-Prüfung der aktiven Systemfingerprints bestanden.

| Artefakt | SHA-256 / Ergebnis |
|---|---|
| `test-aux.kc`, 22.069.248 Bytes | `902319f30c2feff3f7c0a6716b9f32dec6cbdb5bb01d4c8e87bbd711afeee6bb` |
| Aktive AuxKC (nach Preflight und nach den Tests erneut abgelesen) | `18d3ed5998581dc5ee183da2fc56e01802282e9cf9523e3db809f960afcce24f` |
| `preflight.json` | `result: passed`, `baseline_unchanged: true` |

Der vorhandene Preflight verlinkt weiterhin die übrigen aktiven Abhängigkeiten einschließlich des vorhandenen NMTrustList-Kexts. Die gesonderte Trust-Vorschau wurde nicht in die aktive Collection übernommen.

### Vollständiger offizieller Host-Runner

`tools/run_all_tests.py -j 4` (325 gemeldete Tests) lief als normaler Benutzer. Die anfänglichen sechs Eingabefehler wurden ohne Installation von Werkzeugen durch vorhandene lokale Header und zstd behoben. Der zweite vollständige Durchlauf verwendete:

- `NVDEC_HEADERS` aus dem geprüften OGD-Archiv des Stand-U-Builds
- `NVMTL_VULKAN_INCLUDE` und `CPATH` aus dem gepinnten Mesa-Include des Bug-001-Builds
- `ZSTD=/usr/local/bin/zstd`

| Lauf | Bestanden | Fehlgeschlagen | Übersprungen | Nicht vom Runner ausgeführt |
|---|---:|---:|---:|---:|
| Initial, alle 325 | 300 | 13 | 0 | 12 |
| Mit lokalen Eingaben, alle 325 | 306 | 7 | 0 | 12 |
| Basiscommit, gezielte Wiederholung der anfänglich 13 Fehler unter gleichen Eingaben | 6 | 7 | 0 | 0 |

Alle sieben verbleibenden Fehler sind mit derselben Fehlersignatur auf dem unveränderten Stable-Worktree `vt-341`, Commit `3dbbec38`, reproduziert.

| Test | Befund in Stand U und Stable |
|---|---|
| `test_install_amfi_note.py` | Zwei erwartete Hinweisausgaben fehlen. |
| `test_iop_flip_gate.py`, `test_iop_flip_outcome.py`, `test_iop_present_path.py` | Die Tests suchen die frühere `nvAccelIopFlip`-Funktionssignatur. |
| `test_notebook_power_wiring.py` | Die vorhandene Prüfung „the kext stops the manager before the adapter goes away“ schlägt fehl. |
| `test_sysctl_allowlist.py` | Die sechs bereits bekannten Custom-sysctls fehlen in der statischen Allowlist des Tests. |
| `test_tree_layout.py` | Die Upstream-Whitelist kennt das bereits in Stable enthaltene `custom/`-Verzeichnis nicht. |

Von den 12 explizit ausgelassenen Tests wurden acht regulär separat erfolgreich ausgeführt: Claims (C), HDA-MSI-Repair, DMA-Segments, Page-off-Lifecycle, NVRM-Utilization, NVRMFB-Audio-Match, Primary-GPU-Range und NVIDIA-Patchkette. Für die Patchkette wurde das auf SHA-256 geprüfte unveränderte NVIDIA-Quellarchiv extern temporär entpackt; alle Patches bestanden ohne Fuzz.

Der DLSS-Worker-Test hat laut dokumentierter Buildzeile sowohl in Stand U als auch Stable denselben Linkerfehler (fehlende drei Stand-in-Symbole). Der eigenständige Worker-Selbsttest besteht mit `-Wl,-dead_strip` (ungenutzte GPU-Pfade entfernt), ohne Quelländerung. Damit sind neun der zwölf Runner-Auslassungen mit ergänzender Ausführung abgedeckt, acht regulär und eine mit alternativer Linkeroption.

Drei Tests bleiben ohne vollständiges Resultat:

- `test_gl_translation.py`: Übersetzerbibliothek vorhanden; `spirv-val` und `spirv-as` fehlen.
- `test_resource_phi_fold.py`: kompilierte Cargo-`spirv`-Abhängigkeit fehlt.
- `test_fcwarm.py`: erforderliche feste AIR-Fixture und zwölf konkrete Funktionskonstanten-Sätze fehlen.

Keine Toolchain wurde installiert, keine Rust-/NVK-Vorschläge integriert und keine Referenzdatei im Stable- oder Entwicklungsbranch verändert. Die fehlenden Eingaben und Bestandsfehler bleiben ausdrücklich vermerkt; ein vollständig grüner Host-Runner wird nicht behauptet.

### Nachweis unveränderter produktiver Zustand

Nach allen Tests wurden 18 lesbare aktive Stand-U-Referenzdateien (inklusive NMXAudio und Encoderkopien), die drei MP510-Sensordateien und die aktive AuxKC erneut gehasht. Sämtliche Referenzwerte stimmten. Der MP510-EFI-Manifestvergleich ergibt weiterhin 241/251 identische Referenzdateien, drei veränderte, sieben fehlende und acht zusätzliche Dateien; die drei veränderten Hashes sind exakt dieselben wie im vorausgehenden Vergleich. Kein Installationsvorgang oder System-/EFI-Schreibzugriff wurde ausgeführt.

Protokolle im privaten Buildordner `.git/local/stand-u-integration-3/`: `preflight.json`, `preflight.log`, `full-project-tests.log`, `full-project-tests-with-inputs.log`, `full-project-baseline-failures.log`, `additional-project-tests/results.json` und `post-test-integrity.json`.

## Zentrale Stable-Referenz

Stand U wurde per Fast-forward von `3dbbec38503886232778369a658c9d61fdf9330b` in `custom/3.4.1-rtx5080-stable` übernommen. Der Fast-forward erhält die 39 einzelnen Stand-U-Patch-Commits und die lineare Port-Historie. Die Referenz für die abgenommenen reproduzierten Binärdateien und den privilegierten privaten Preflight ist `eef8d2ed8de1ad0480c201980841758f246619c3`; die nachfolgende Referenzdokumentation ändert ausschließlich das Inventar-Metadatum und Dokumentation. Der neue Tag `custom-accepted/3.4.1-stand-u` bezeichnet den vollständigen Stable-Stand einschließlich dieser Dokumentation. Die offiziellen und früheren Abnahmetags bleiben erhalten.

Die 33 bisherigen Pflichtpatches bleiben mit unveränderten Identitäten im Inventar (32 lokal angewendet, eine Upstream-Disposition); alle 39 Stand-U-Patches einschließlich 0039 sind lokal angewendet. Der 0027-Diagnosebranch wird nicht zusammengeführt. G und die ungebauten Rust-/NVK-Vorschläge bleiben außerhalb des zentralen Referenzstands.

Die sieben reproduzierten Basisfehler und die drei fehlenden Testeingaben sind dokumentierte Altlasten bzw. Umgebungsblocker. An ihren Tests oder Produktivpfaden wird im Rahmen dieses Abschlusses nichts geändert. Die Abnahme dieses Quellstands beruht auf dem binäridentischen Stand U und den privaten Build-/Preflight-Prüfungen; Langzeit-, Party- und Wake-Abnahmen bleiben offene Hardwareprüfungen.
