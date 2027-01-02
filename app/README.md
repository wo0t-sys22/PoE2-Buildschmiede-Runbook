# Buildschmiede Runbook

Kampagne, Bosse, Builds, Preise und Atlas direkt im Spiel, für Path of Exile 2 ab 1.0. Die Versionsnummer steht in den Optionen links unten.

## Starten

**Windows mit Setup:** Setup öffnen, danach „Buildschmiede Runbook“ im Startmenü starten. Python ist dabei.

**Windows mit ZIP:**

1. Die ganze ZIP über **Alle extrahieren** in einen Ordner entpacken, in den du schreiben darfst.
2. Einmal **Voraussetzungen installieren.cmd** öffnen. Die Datei prüft, ob Python 3.10 oder neuer mit Tcl/Tk da ist, und lädt es sonst herunter.
3. **Buildschmiede Runbook starten.cmd** öffnen.

**Linux (Vorschau):** Als AppImage oder als Archiv mit `sh Buildschmiede-Runbook-starten.sh`. Voraussetzungen, Hinweise zu Wayland und die Unterschiede zu Windows stehen in der **LIES MICH.txt** des Archivs. Pfade wie `app\userdata` schreiben sich dort `app/userdata`.

Starte PoE2 im **Fenster** oder **randlosen Fenster** und betritt ein Gebiet. Das Runbook findet das Spiel-Log in Steam-Bibliotheken und den üblichen Installationsordnern. Klappt das nicht, wähle unter **Optionen → Start & Updates → Client.txt wählen** die Datei im Ordner `logs` deiner PoE2-Installation und wechsle einmal das Gebiet.

## Beim ersten Start

Du wählst drei Dinge. Alle lassen sich später in den Optionen ändern.

- **Sprache:** Deutsch, Hybrid (deutsche Texte, englische Spielbegriffe) oder English.
- **Erfahrung:** Sie bestimmt, wie viel du siehst.
- **Kampagne:** „Intelligent“ zeigt immer dein nächstes Ziel, „Intelligent (Modern)“ Ziel und Weg auf einen Blick, „Kompakt (Legacy)“ eine kurze Checkliste, „Ausführlich (Legacy)“ Aufgaben mit Erklärungen.

| Erfahrung | Was du siehst |
| --- | --- |
| **Ich bin neu** | Nächster Schritt, Builds und eine Suche, die alles findet |
| **Ich kenne die ersten Schritte** | Dazu Bosse, Crafting und Atlas |
| **Ich kenne die Mechaniken** | Dazu Werkzeuge fürs Endgame, Speedrun-Timer und Boss-Zeit |
| **Ich öffne zuerst PoB** | Alles, auch Experimente wie der Blueprint-Planer |

## Bedienen

Oben sitzen vier Reiter: **Gebiet**, **Build**, **Nachschlagen** und **Endgame**. Darunter durchsucht ein Feld das ganze Runbook, auf Deutsch und Englisch. Mit „Ich bin neu“ stehen dort stattdessen „Was suchst du?“ und drei Fragen. Das Zahnrad öffnet die Optionen, das Auge klappt das Runbook ein, das Schloss sperrt und entsperrt es.

Gesperrt bleiben Reiter, Links und Schaltflächen anklickbar, Klicks auf Text und freie Flächen gehen ans Spiel. Entsperrt ziehst du das Runbook am Gebietstitel an seinen Platz.

| Taste | Funktion |
| --- | --- |
| **F8** | Runbook ein- oder ausblenden, öffnet es auch aus dem runden Knopf |
| **F9** | Runbook sperren oder entsperren |
| **F10** | Runbook beenden |
| **Alt+R** | Runbook-Taste, eine für alles: Preis-Check vom Item unter der Maus, sonst Runenbuch, Ritual und Truhe, unter Windows auch der Brunnen der Seelen |
| **Alt+F** | Itemfilter: FilterBlade öffnen und wieder ausblenden |
| **Strg+Umschalt+F** | In die Suche springen |
| **Strg+Umschalt+F9** | Runbook zurückholen, wenn es sich nicht bedienen lässt |

Unter **Optionen → Alle Tasten** änderst du sie: Feld anklicken, Taste drücken, fertig. Die Rücktaste schaltet eine Taste aus. Die Tasten gelten nur in PoE2 und im Runbook, F8 und Strg+Umschalt+F9 holen das Runbook überall zurück. Speedrun-Timer und Boss-Zeit haben anfangs keine Taste.

Hast du das Runbook schon vor 2.3 benutzt, bleiben deine Tasten: Alt+E und Alt+R machen dann beide alles. Unter **Optionen → Preis-Check** legst du den Preis-Check auf eine eigene Taste, die andere liest dann Runenbuch, Brunnen der Seelen, Ritual und Truhe.

Breite, Zoom, Höhe und Transparenz stehen unter **Optionen → Aussehen → Größe**. Dort findest du auch die Farben und die Anordnung, zum Beispiel als eigenes Fenster für den zweiten Monitor. In den Optionen führt **Strg+F** zu jeder Einstellung, auch wenn du nur beschreibst, was dich stört.

## Kampagne und Bosse

Der Reiter **Gebiet** folgt dir durch alle sechs Akte. Er zeigt das nächste Ziel, den Weg, dauerhafte Boni und Nebenziele. Erledigtes hakst du ab. Das **Kampagnenbuch** öffnet jedes Gebiet auch vorab. Eine frische Checkliste beginnst du unter **Optionen → Checkliste → Neue Run-Checkliste**.

Der **Boss-Guide** zeigt die wichtigen Angriffe mit dem, was der Boss macht, und dem, was du machst. **Im Kampf** kürzt das auf ein Zeichen und wenige Wörter je Angriff. In bekannten Boss-Gebieten öffnet er sich selbst, das stellst du unter **Optionen → Bosse** ein.

## Builds

Der Reiter **Build** zeigt Skills, Rotation, Gear und Passivbaum für deine Stufe. Unter **Optionen → Builds** oder in der Build-Auswahl fügst du eigene Builds ein:

- Link oder Code von buildschmiede.de, Path of Building 2 oder poe.ninja
- Dateien aus Mobalytics (ZIP oder `.build`), Path of Building 2 (XML) oder von der Buildschmiede (JSON)

Der **Blueprint-Planer** zeigt einen Build Schritt für Schritt, vergleicht ihn mit deinem Charakter und sagt, was noch fehlt. Er gehört zu „Ich öffne zuerst PoB“ und öffnet sich auch mit **Strg+Umschalt+Alt+B**.

## Preise, Crafting und Itemfilter

- **Preis-Check:** Mit der Maus auf ein Item zeigen und **Alt+R** kurz drücken. Du bekommst zwei Preise, „Schnell weg“ und „Mit Geduld“, und unter „Crafting“ den Zustand des Items. Es sind Schätzungen aus aktuellen Angeboten, keine Verkaufspreise.
- **SSF-Modus:** Unter **Optionen → Preis-Check**. Alt+R zeigt dann nur, was dein Item kann. Es geht keine Anfrage an die Handelsseite.
- **Runenbuch, Ritual und Lagertruhe:** Liegt die Maus auf keinem Item, schreibt **Alt+R** die Preise neben die Belohnungen im Runenbuch, an Uniques und Omen im offenen Ritual-Fenster und rechnet den Wert eines Spezialfachs in der Lagertruhe zusammen, zum Beispiel des Währungsfachs. Im Ritual heißt „–“ kein Marktpreis, „?“ nicht sicher erkannt und „8?“, dass zwei Items gleich aussehen und eines davon keinen Marktpreis hat.
- **Markt:** Preise aller Währungen und Materialien mit Verlauf und Umrechner. Die Preise stammen von poe.ninja und werden stündlich aktualisiert.
- **Crafting-Werkbank:** Rezepte, dein Wunsch-Item, eine Anleitung Schritt für Schritt und eine Werkbank zum Ausprobieren. Dein Item liest du mit Strg+C ein.
- **Itemfilter:** FilterBlade als Seite in deinem HUD, auf Wunsch in einem großen Fenster. Unter Linux öffnet es sich im normalen Browser.

Alles zusammen steht unter **Nachschlagen → Tools**, dazu Regex, Affixe, Respec, PoB2-Konverter und Notizen.

## Atlas

Der Reiter **Endgame** begleitet dich vom ersten Wegstein bis in die hohen Stufen. Im **Atlas-Planer** wählst du ein Ziel und siehst Atlasbaum, Atlasmeister, Wegstein und Tafeln mit Preis. **Farm** führt dich im Spiel durch dieselben Schritte.

## Level und Speedrun

Unter **Optionen → Kampagne → Bosse und Level** schaltest du Level und Speedrun-Timer einzeln aus und wieder ein. Beide stehen von Anfang an als kleine Kapseln im HUD, der Timer ab der Stufe „Ich kenne die Mechaniken“. Die Skala neben deinem Level zeigt in Grün, wo es volle XP gibt, der Punkt bist du: grün heißt volle XP, gelb einen Malus, rot höchstens 75 %. Zeigst du mit der Maus auf eine Kapsel, erklärt sie sich und lässt sich dort ausblenden. Dein Level liest das Runbook aus dem Spiel-Log, du kannst es dort auch von Hand setzen.

Der runde Knopf startet und pausiert den Timer. Ein Klick auf die Zeit öffnet die Aktzeiten mit dem Abstand zu deiner Bestzeit. Der Timer erkennt neue Akte selbst. Für eine Bestzeit startest du im ersten Gebiet und spielst alle sechs Akte ohne Pause. **Reset** setzt nur den aktuellen Lauf zurück.

Die zwei Pfeile oben im Fenster lassen nur die Zahlen stehen, groß und mit Hundertsteln wie in LiveSplit: grün im Lauf, rot hinter deiner Bestzeit, grau in der Pause. Fährst du mit der Maus darüber, kommen Start, Reset, große Ansicht und Schließen. Dieselbe Wahl steht in den Optionen beim Timer.

Das offene Fenster bleibt stehen, auch wenn du das HUD mit F8, dem Auge oder dem Runbook-Knopf ausblendest. Zu geht es über sein Kreuz.

## OBS

Die Adresse steht unter **Optionen → Website und Stream** zum Kopieren. Hat das Runbook beim Start einen anderen Port gewählt, ist sie dort schon angepasst.

- `http://127.0.0.1:8765/hud-overlay.html` zeigt das Runbook mit echter Transparenz an derselben Stelle wie auf deinem Bildschirm, samt Preis-Check und den anderen Fenstern. Die Handelsseite neben dem Preis-Check erscheint dort nur mit der Option **Handelsseite im Stream zeigen** (nur Windows): Zuschauer sehen dann auch deinen Accountnamen und die Namen der Verkäufer. FilterBlade erscheint dort nicht. Breite und Höhe der Browserquelle stellst du auf die Auflösung deines Spielmonitors.
- `http://127.0.0.1:8765/race-overlay.html` zeigt Gebiet, Level, XP, Zeit und Tode für Rennen.
- `http://127.0.0.1:8765/overlay.html` zeigt den Guide mit Reitern.

Eine Fensteraufnahme geht auch, sie kennt aber keine Transparenz. Das Fenster heißt „Buildschmiede Runbook – Kampagne“, der Timer „Speedrun Timer – Buildschmiede Runbook“. Der Filter **Farbschlüssel** mit der Farbe `#010101` blendet das Schwarz aus.

## Updates

| Deine Fassung | So kommt das Update |
| --- | --- |
| **Windows-Setup** | „Aktualisieren“ in der Meldung oben im Runbook. Es lädt, installiert und startet das Runbook neu. Von Hand: **Nach Updates suchen**, das runde Zeichen neben der Version in den Optionen. |
| **AppImage** | Genauso, das AppImage ersetzt sich selbst. |
| **Arch-Paket (AUR)** | Über deinen Paketmanager. |
| **ZIP oder Linux-Archiv** | Das Runbook meldet die neue Version und öffnet den Download. Entpacke sie in einen leeren Ordner und nimm dein Profil mit, siehe unten. |

## Dein Profil

Einstellungen, Checklisten, Notizen und Builds liegen auf deinem PC:

- ZIP und Linux-Archiv: `app\userdata`
- Windows-Setup: `%LOCALAPPDATA%\Buildschmiede\PoE2-Companion`
- AppImage und Arch-Paket: `~/.local/share/Buildschmiede/PoE2-Companion`

Für eine neue ZIP beendest du das Runbook mit **F10** und kopierst den ganzen Ordner `app\userdata` in den neuen Ordner `app`. Darin liegen unter anderem:

- `poe2_hud_preferences.json`: Einstellungen und Tasten
- `poe2_overlay_window.json`: Position, Größe und Zoom
- `poe2_location_settings.json`: Pfad zur Client.txt
- `poe2_guide_settings.json`: Ansicht der Kampagne und gewählter Build
- `poe2_checklists.json` und `poe2_race_state.json`: Checklisten, Läufe und Bestzeiten
- `poe2_private_notes.json` und `poe2_private_notes_images`: Notizen
- `build-import-interface`: deine Builds
- `poe2_item_filter.json` und `poe2_item_filter_plan.json`: deine Itemfilter

Wechselst du von der ZIP zum Setup, übernimmt es bei der ersten Installation auf Wunsch Einstellungen, Checklisten und Bestzeiten. Eigene Builds fügst du danach neu ein, Notizen kommen nicht mit.

## Wenn etwas hakt

- **Das Runbook liegt hinter dem Spiel:** In PoE2 **Fenster** oder **Randloses Fenster** einstellen, dann F8 drücken.
- **Es lässt sich nicht bedienen:** **Strg+Umschalt+F9** drücken oder das Runbook noch einmal starten. Der zweite Start holt das laufende nach vorn.
- **Zu groß oder zu klein:** **Optionen → Aussehen → Größe**.
- **OBS zeigt 404:** Die Adresse unter **Optionen → Website und Stream** neu kopieren.
- **Eine Datei fehlt:** Die ganze ZIP neu in einen leeren Ordner entpacken und dort starten.
- **Etwas anderes:** **Optionen → Problem melden**. Namen und Zugangsdaten entfernt das Runbook vor dem Senden.

Das Fehlerprotokoll heißt `overlay_fehler.txt` und liegt in deinem Profil.

## Datenaustausch

**Strg+Umschalt+Alt+K** öffnet den lokalen Datenaustausch im Browser. Dort lädst du Kampagne, Bosse, Begriffe, Lexikon, Währungen oder deutsche Spieldaten als Datei herunter oder ersetzt sie durch eigene. Importierte Daten gelten ab dem nächsten Start.

## Quellen

Spielbegriffe, Spieldaten und Grafiken gehören Grinding Gear Games. Außerdem nutzt das Runbook [PoE2DB](https://poe2db.tw/de/), [PoE2Wiki](https://www.poe2wiki.net/), [Exiled Exchange 2](https://github.com/Kvan7/Exiled-Exchange-2), [RePoE](https://github.com/repoe-fork/repoe) und [NeverSinks Itemfilter](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2). Lizenzen und Einzelheiten stehen in `DRITTANBIETER.md`. Bei Builds und Bossen sind die Quellen im Runbook verlinkt.
