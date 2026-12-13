# Energieprofil für RTX 5080

`NVRM_610_BOOST=apps` ist die offizielle NVK-Umgebungsoption. In `/Library/GPUBundles/nvmtl/nvrm610.conf` lautet die getestete Zeile **`BOOST=apps`**. NVK liest sie direkt. Mit dieser Policy fordert WindowServer keinen Boost an. Andere Anwendungen erhalten weiterhin einen zeitlich begrenzten Boost bei GPU-Arbeit. Die Option wird separat in [runtime-settings.json](runtime-settings.json) verwaltet. Das Patchinventar behält seine 13 IDs.

## Unterstützung und Übernahme

| Version | Offizieller NVK-Code und ausgeliefertes NVK | Stand am Mac |
| --- | --- | --- |
| 3.3 | Apps-Policy und nativer Dateiparser vorhanden. | Mit `BOOST=apps` gemessen und im Alltag aktiv. |
| 3.4.1 | Dieselbe Boost-Implementierung, dasselbe `libvulkan_nouveau.dylib` mit identischem SHA-256. | Quell-, Paket- und Regressionstests. Laufzeitmessung unter 3.4.1 steht aus. |

Beide offiziellen Installer ersetzen das Verzeichnis `nvmtl`. Anschließend hängen sie zulässige `NVMTL_*`-, `NVK_*`- und `NVRM_*`-Zuweisungen aus dem exakt markierten Block `# --- my settings, kept on update ---` bis `# --- end my settings ---` an. Schlüssel und Werte müssen dem Filter in `package/install.sh` entsprechen. Einstellungen außerhalb des Blocks sowie `BOOST=apps` innerhalb des Blocks fallen bei dieser Übernahme weg. Die Langform im Block kann über das Metal-Plugin die Prozessumgebung setzen. Der direkte NVK-Dateiparser sucht nach `BOOST=`, wobei die Prozessumgebung Vorrang hat.

Unser Build legt die native Kurzform in der **lokal vorbereiteten Paketkonfiguration** ab und berechnet deren Prüfsumme neu. So gelangt sie beim Ersetzen der Datei in die Installation. Das Paket behält die übrigen offiziellen Vorgaben. Die normale Übernahme benutzerdefinierter Zeilen durch den Installer bleibt erhalten. Bei einem eigenen Installationsweg muss die geprüfte `nvrm610.conf` berücksichtigt und der vorhandene Benutzerblock erhalten werden. Ein direkt eingespieltes offizielles Update kann die Kurzform entfernen.

## Prüfung vor und nach einem Update

- Für ein neues Release den NVK-Aufruf von `nvrm610_value("BOOST")`, den Vorrang der Umgebung, den Apps-Zweig für WindowServer und Anwendungen sowie das Kopieren und Filtern der Konfiguration im tatsächlichen Release-Paket prüfen. Dann erst Quell-, NVK-, Installer- und Konfigurationshashes im gesonderten Release-Eintrag freigeben. `port.py` stoppt bei fehlendem Review oder geändertem Quellstand. `build.py` stoppt bei abweichenden Paketbestandteilen und testet den Boost-Zweig und die Übernahme in temporären Dateien.
- Vor der Installation den Paketinhalt mit `python3 custom/boost.py 3.4.1 --root .git/local/build-3.4.1/pkgroot` prüfen. Nach der Installation auf dem entsprechenden Branch `python3 custom/boost.py 3.4.1` ausführen. Für die laufende 3.3-Referenz den 3.3-Branch und `3.3` verwenden. Der Check liest Konfiguration und NVK-Binärdatei, erkennt fehlende oder doppelte Einträge und beanstandet eine überschreibende Langform. Er kann die Umgebung anderer Prozesse und deren aktuell zwischengespeicherte Policy nicht bestätigen.
- Zur Laufzeit den Viermonitorbetrieb, dynamisches Hoch- und Heruntertakten und Lüfterverhalten prüfen. Für einen vergleichbaren Wattwert die Ruhebedingungen der Messreferenz wiederholen. Die gemessenen Werte sind ein Vergleich, keine festen Grenzen für jedes System.

## Messreferenz vom 13. Dezember 2026

NullMoth 3.3 auf der RTX 5080, Tahoe 26.7.1, vier aktive 4K-Displays. Die RUSD-Leistungsaufnahme ist zeitgewichtet. A und B umfassen jeweils zwei Ruhephasen ohne ChatGPT/Codex und ohne Bedienung. In B folgte die Aufzeichnung nach mindestens 65 Sekunden Beruhigung pro Phase und dauerte jeweils rund 122 Sekunden. Kurze Boost-Spitzen sind im Mittel enthalten.

| Messgröße | A · vorher | B · `BOOST=apps` |
| --- | ---: | ---: |
| GPU-Leerlaufleistung | 55,11 W | 34,79 W |
| GPU-Kerntakt im Leerlauf | ca. 2723 MHz | Median 225 MHz in beiden Ruhephasen |
| GPU-Speichertakt | 15001 MHz | 15001 MHz |
| P-State | P0 | P0 |
| Bildwiederholraten | 180/60/60/60 Hz | 180/60/60/60 Hz |

Die Einsparung beträgt **20,33 W bzw. 36,9 %**, berechnet aus ungerundeten Messwerten. Bildausgabe, dynamisches Takten und Lüfterregelung waren nach dem Test im beobachteten Betrieb unauffällig. Die Langzeitstabilität wird weiter im Alltag geprüft. Die Runde liefert keine kalibrierte Steckdosenmessung und keinen quantitativen Leistungsvergleich unter Dauerlast.

Die Originaldaten liegen im lokalen Nachbarprojekt `../rtx5080-telemetry` (relativ zur Repo-Wurzel). Dort stehen `BOOST-AB-ERGEBNIS.md`, `BOOST-AB-VORBEREITUNG.md`, A unter `runs/revision2/closed-suite-20261213-152444/` und B unter `runs/boost-ab/B-20261213-194457/`. Beide Laufordner enthalten `telemetry.txt`, `phases.json` und `summary.json`. B enthält außerdem den Bericht, die Qualitätsprüfung und die abschließende Displayprüfung. Die Auswertung `analysis/boost-ab/analyze_idle.py` verwendet dieselben Messfenster. Dazu Energie aus den beiden gültigen Ruhephasen summieren und durch die erfasste Dauer teilen. Die Rohdaten bleiben im Telemetrieprojekt.

| Referenz | SHA-256 |
| --- | --- |
| A · `summary.json` | `06ed06d8507c72b2b37415508391035e6a4689daf694a4f3baa1d5ee72afb349` |
| B · `summary.json` | `fde4c804f29d6b80ba0a936ac316c444af08252580e3fcdf336f8549fe454cf3` |
| A · `telemetry.txt` | `fa83ce57c9b876610176dc0160dc815b8351fb882eb8563a4db3d45f9e747118` |
| B · `telemetry.txt` | `7ed3ac367c848188f599e1a9d3314246e1ba0d80a2a034cfacf77012b67b305f` |
