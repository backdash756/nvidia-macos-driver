# RTX 5080 · Wake-Diagnose auf Custom 3.3

Diagnosezweig auf Basis von `23bc3f68` mit dem produktiven Custom-3.3-Patchsatz einschließlich BUG-001. Der Z690-Test unter Tahoe 26.7.1/25G241 erreicht rund 6 min 25 s Hardware-Sleep bis PWRB. Anschließend bleibt das Bild mit einem aktiven Display eingefroren.

## Eingrenzung

- **NVRM und NVKMS.** PCI-Konfiguration und ReBAR werden wiederhergestellt, `PMC_BOOT_0` antwortet. RM-Resume, Wiederstart der Benutzerkanäle und NVKMS sind nach rund 880 ms zurück. NVRM öffnet sein RM-Gate vor der Framebuffer-Benachrichtigung.
- **Framebuffer.** Der asynchrone GPU-Wake sieht Head 0 noch ohne Display-Power. Der nachfolgende NVRMFB-Power-Aufruf schaltet Head 0 ein, und der NVKMS-Modus-/Surface-Commit meldet Erfolg. `setHeadPower()` hält dabei das Display-Gate. Seine Freigabe liegt vor den IOGraphics-Family-Benachrichtigungen. Ein Erst-Commit belegt noch keine neue Bildfläche aus NVAccel oder WindowServer.
- **Offener Übergang.** Die Family-Wake-Meldung und der Abschluss des PMRD-Wake-Übergangs fehlen. WindowServer registriert nach Wake noch HID-Verbindungen. Nach dem Reset meldet `pmset` den PEG1-Power-State-Fehler ohne konkreten Kext. Das Zeitfenster enthält außerdem den bekannten XHCI-Save-State-Fehler. Hub und Bluetooth-Controller enumerieren danach erneut. Ein Zusammenhang des XHCI-Fehlers mit der fehlenden GPU-Quittierung ist offen.

## Instrumentierung und Auswertung

Der Patch erweitert die vorhandenen NVRMFB-Logs. Er erfasst DDC-Rückkehr, gewählten Family-Wake- oder DidPowerOn-Pfad, Ein- und Austritt des synchronen Gates, Rückgaben von DidWake und DidPowerOn sowie die Paging-Freigabe und Rückgabe von `kIOPMAckImplied`. Er fügt keine Änderung der Power-Policy, Lock-Reihenfolge oder Benachrichtigungen hinzu. Die Marker verwenden den vorhandenen Logger und benötigen kein zusätzliches Boot-Argument.

| Letzter Marker | Nächster Prüfpunkt |
|---|---|
| Nach DDC oder Display-Commit nur der DidPowerOn-Fallback | `fSysSlept/pagingState` gegen Sleep-Benachrichtigung und laufenden IOGraphics-Power-Übergang prüfen. |
| Gate-Aufruf ohne Eintritt | IOGraphics-Workloop-Gate und Thread, der das Gate hält oder auf dessen Aktivierung wartet, korrelieren. |
| Gate-Eintritt ohne Rückgabe einer Benachrichtigung | Den zuerst blockierenden synchronen Client in DidWake/DidPowerOn bestimmen. Die Wiederholungen von DidWake(false) sind einzeln erkennbar. |
| Paging-Wake und implied Ack vollständig | Nächsten PCIe-/IOPM-Teilnehmer und ersten neuen NVAccel-Present/Flip prüfen. Ein lokales implied Ack allein bestätigt den PEG1-Wake noch nicht. |

Der vorhandene `build/fb_build.sh` mit Tahoe-SDK 26.5 und den OGKM-620.70.06-Headern baute Referenz und Diagnosevariante. Der Referenzbuild hat bytegleiches `__TEXT,__text` zur installierten NVRMFB-Binärdatei. `test_display_power_retry.py` und `test_fb_bounded_gate.py` bestanden. Für den Test wird nur NVRMFB mit dem verifizierten Bundle-Inventar von 3.3 bereitgestellt. Referenzstände und Release-Patchinventar bleiben auf ihren bisherigen Zweigen. Die hardwareseitige Prüfung braucht eine separate Tahoe-Testinstallation und deren AuxKC.
