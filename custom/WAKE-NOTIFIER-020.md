# Custom 3.3 · Blockierter DidWake-Aufruf

Auf dem RTX-5080-Z690-System trat die eingefrorene GUI nach 168,472 s Hardware-Sleep und gezieltem PWRB-Wake erneut auf. Der geladene Trace-Build wurde vor dem Lauf über seine Mach-O-UUID bestätigt.

- RM und Benutzerkanäle kehrten mit Status 0 zurück. NVKMS war bereit, der erneute Modus-/Surface-Commit für Head 0 war erfolgreich.
- `setPowerState(1)` erreichte mit `fSysSlept=1` und `pagingState=0` den Family-Wake-Pfad. `runAction` betrat die Gate-Aktion. Der Aufruf `deliverFramebufferNotification(kIOFBNotifyDidWake, true)` kehrte im erfassten Boot nicht zurück.
- Auf genau diesem Thread meldete `IOAccelDisplayPipe::display_change_handler` für Event 4 einen vollständigen Rücklauf nach rund 85 µs. DidWake(false), DidPowerOn, Paging-Freigabe und implied Ack fehlen. Nach dem Reset meldete `pmset` erneut PEG1. Der bekannte XHCI-Fehler ging dem erfolgreichen Grafik-Commit voraus. Der Bluetooth-Daemon stürzte später im Wake-Fenster ab.

Die IOGraphics-Funktion liefert synchron an mehrere Clients. Ein beendeter IOAccel-Callback grenzt deshalb die Suche ein, benennt aber den tatsächlich wartenden Client nicht. Apples nativer `handleEvent(DidWake)` setzt Paging und signalisiert `fServerConnect` vor DidWake(true). Das wurde auch im untersuchten Tahoe-Binary bestätigt. Native Callbacks laufen im IOGraphics-Power-Kontext. Der Custom-Aufruf hält das Framebuffer-Gate und läuft synchron auf dem aufrufenden Thread. Der Stack des wartenden Threads muss zwischen Abhängigkeit von Paging, einem weiteren Gate und einem anderen Client-Wartepfad unterscheiden. [Apple IOGraphics-599](https://github.com/apple-oss-distributions/IOGraphics/blob/IOGraphics-599/IOGraphicsFamily/IOFramebuffer.cpp)

Dieser Build protokolliert am Gate-Aufruf die Thread-ID und den Workloop-Thread-Kontext sowie unmittelbar vor DidWake(true) Thread-ID, offenen Sleep-Zähler und Paging-Zustand. Die Reihenfolge und der Ort der Wake-Aufrufe bleiben gleich. Eine einmalige, am Marker ausgelöste Stack-Erfassung im Projekt ist für den nächsten Lauf vorbereitet. Für die spätere Fehlerkorrektur den Stack des markierten Threads mit eventuell sichtbarem Gate-Owner und den noch aktiven Clients abgleichen.

Tahoe-SDK 26.5 und vorhandene OGKM-Header bilden dieselbe Buildbasis wie in Auftrag 018. NVRMFB kompilierte und linkte ohne Warnungen. Die vorhandenen Display-Power-Retry- und Bounded-Gate-Tests bestanden. Die neue Instrumentierung ergänzt ausschließlich `thread_tid` und `current_thread` als Imports.
