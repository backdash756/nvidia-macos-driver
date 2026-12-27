# IOMMU-Hardwareabnahme · Custom 3.3

## Verbindlicher Referenzstand

Hardwarekandidat 3, Commit `d9308f1ee5dee4131899cd8b7882995a774f0e07`, auf der zuvor abgenommenen Basis `5c62e9d0b35056c57cc3f036ffab0e8b3090ae89`. Die gesamte Entwicklung ist als `NM-IOMMU-DMA`, `NM-IOMMU-HOST-CONTIG` und `NM-IOMMU-HDA-WAKE` Pflichtbestandteil des Custom-Patchinventars. Der Referenzzweig `custom/3.3-rtx5080` enthält alle 30 Patches und die bestehende Port-/Buildprüfung. Jede weitere Version benötigt die vollständige geprüfte Disposition aller IDs. Das noch unvollständige historische 3.4.1-Portinventar ist keine Freigabe für einen neuen Build.

## Hardwarebestätigung

Der Auftraggeber bestätigt auf RTX 5080 und DeckLink 4K Extreme 12G unter macOS 26.7.1/25G241: mit `DisableIoMapper=false` stabile GUI, Erkennung der DeckLink durch Desktop Video 16.6 und wiederholt unmittelbaren erfolgreichen Sleep/Wake. Die vorangehenden GUI-Freezes und die Wake-Panic treten im bestätigten Umfang nicht mehr auf. Kandidat 2 war mit `DisableIoMapper=true` einschließlich zweier erfolgreicher Sleep/Wake-Zyklen hardwareseitig bestätigt. Kandidat 3 behält den direkten DMA- und MSI-Pfad; ein separater erneuter Hardwaretest des direkten Modus mit Kandidat 3 wurde noch nicht ausdrücklich berichtet. Quantitative GPU-Leistung, Langzeitlast, praktische HDMI/DP-Audiowiedergabe, Hybrid-/Laptop- und macOS-15-Hardwaretests bleiben offen.

## Technische Übergabe

- NVRM erhält pro GPU einen referenzierten nativen Mapper und eigene IOVA-Abbildungen. CPU-physische PTEs bleiben getrennt; zusammenhängende Firmwarepuffer werden host-physisch zusammenhängend allokiert und geprüft. Page-off behält native Pins und DMA bis zum belegten CE-Abschluss bzw. erfolgreicher Kanalstilllegung; unbestätigte Freigaben werden begrenzt quarantänisiert.
- Der AppleVTD-HDA-Wake nutzt die vier bestehenden MSI-Prüfzeitpunkte. Zwei aufgezeichnete Wake-Adressen dekodierten außerhalb der nativen 512 Einträge. Nur ein ungültiger Index bei identisch bestätigter Geräte-/Controller-/Vektorzuordnung wird repariert. Keine Änderung der Interrupt-Remapping-Tabelle. Der genaue native Schreiber der Adressverfälschung ist noch offen.
- Der Paketbau muss die geprüfte `IOPCIUseDeviceMapper=true`-Personality sowie die kompatiblen NVAccel-15-/26- und NMIntelFB-Binaries übernehmen. Die beiden neuen Hosttests sind verpflichtend. Der offizielle Hauptzweig kann die drei funktionalen Commits prüfen und übernehmen; in späteren Custom-Portplänen kann eine nachweislich gleichwertige Upstream-Implementierung als `upstream` dispositioniert werden. Keine zweite Implementierung pflegen.

## Reproduzierbare Referenz

NVIDIA 620.70.06, SDK 26.5, Apple clang 21.0.0. Die NVIDIA-Archive wurden vollständig unabhängig zweimal gebaut und deterministisch archiviert. RM SHA-256 `5920b84eb9ff78ba9e92dc563259f44429be2433a850e93d546c772ae5f8ed13`, NVKMS SHA-256 `e5ff7df71d5c1b3855d7ed1c39330167c9c44809317d975cae6c9b05163cdbc1`. Kandidat 3 besitzt drei identische unsigned Builds und zwei identische signierte Builds. 25/25 bestehende Custom-Regressionen und sieben zusätzliche Tests bestanden. Authentifizierte AuxKC mit elf erwarteten Einträgen installiert und geprüft.

| Komponente | Mach-O-UUID | Signierter Executable-SHA-256 |
|---|---|---|
| NVRM | BFF3207D-CFEB-32F4-9910-25BD7FDB85FE | b2860bd3ac9ebc9a19b828f01b546e7f1c5054d501e756c8c6481ef8d1bc4694 |
| NVAccel | 8648856B-69C7-3AD4-A66F-9F765478CEFC | 0019311aff37cdd8c7f82fb2ae303bb5ba97e55f61ede2c810ad3c97021f34cf |
| NVRMFB | 7FBC28A7-F136-3F26-9816-0E435DB69368 | c04a5173b7adce13d1093dffd425a173c180564b92df876e4ef60adc0c978c7a |

Private Rohlogs, Systemdaten, Firmware, proprietäre Binärpakete und Rollbacks bleiben außerhalb der Git-Historie. Für den DeckLink-DExt-Auftrag ist der simultane Betrieb mit RTX 5080 und funktionierendem Sleep/Wake bestätigt; DeckLink-Erkennung ohne IOMapper ist nicht Teil dieser Abnahme.

## Integrationsprüfung

`custom/port.py verify 3.3` bestätigt alle 30 Dispositionen einschließlich finaler Dateihashes. Der aktualisierte Paket-Stagingschritt erzeugt aus den bereits reproduzierten unsigned Artefakten erneut byteidentische signierte NVRM-/NVAccel-Tahoe-Executables und prüft die kompatiblen NVAccel-15-/NMIntelFB-Bundles. Die vollständige Neubildung des offiziellen 3.3-Paketarchivs wurde in dieser Integrationsphase nicht erneut ausgeführt; das exakte Originalarchiv ist lokal nicht mehr vorhanden. Die hardwaregeprüften Binärdateien stammen aus den vorherigen reproduzierbaren Builds. Der historische 3.4.1-Zweig bleibt ein älterer Stand; ein neuer Port muss auch die dort bislang fehlenden 13 Wake-/HDA-Dispositionen und die drei neuen IOMMU-Patches vollständig prüfen.
