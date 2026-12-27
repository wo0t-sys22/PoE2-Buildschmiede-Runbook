# Drittanbieter und Quellen

Das Buildschmiede Runbook nutzt Daten und Inhalte aus den folgenden Quellen. Die Rechte daran liegen bei den jeweiligen Inhabern. Der Hinweis „Alle Rechte vorbehalten“ im [README](README.md) gilt nur für den eigenen Code und die eigenen Texte der Buildschmiede.

## Grinding Gear Games

Spielbegriffe, Spieldaten sowie die Grafiken für Gegenstände, Gemmen, Passivbaum, Währungen, Klassen und Aszendenzen (`app/poe2_build_art.zip`, `app/poe2_currency_art.zip`, `app/poe2_blueprint_art.zip`) stammen aus Path of Exile 2. Sie gehören Grinding Gear Games und werden in diesem kostenlosen Fanprojekt gemäß deren Nutzungsbedingungen verwendet. Dieses Projekt steht in keiner Verbindung zu Grinding Gear Games. Path of Exile ist eine Marke von Grinding Gear Games.

## Datenquellen

| Quelle | Verwendung | Lizenz |
| --- | --- | --- |
| [Exiled Exchange 2](https://github.com/Kvan7/Exiled-Exchange-2) | Handelstexte für den deutsch-englischen Abgleich, ein Währungsicon | MIT, siehe unten |
| [PathOfExile_Translated](https://github.com/gw1108/PathOfExile_Translated/tree/0b5e587d69b433cfe277f5689876951fd1beff47/dist/poe2) | Sprachdaten, extrahiert über RePoE (Stand 4.5.4.3) | MIT, siehe unten |
| [NeverSink's Item Filter für PoE2](https://github.com/NeverSinkDev/NeverSink-Filter-for-PoE2) | Farben, Größen, Töne und Minimap-Symbole des Standardstils für Itemfilter, die das Runbook selbst schreibt (`app/poe2_item_filter_build.py`). Einteilung und Regeln sind eigene Arbeit. Dazu Auszüge echter FilterBlade-Exporte als Testdaten (`tests/fixtures/item-filters`). | MIT, siehe unten |
| [FilterBlade](https://www.filterblade.xyz/) | Der Itemfilter unter Tools öffnet die unveränderte Seite von FilterBlade in einem Browserfenster; die Kachel zeigt ihr Symbol | gehört FilterBlade |
| [RePoE](https://github.com/repoe-fork/repoe) | Werkzeug, mit dem die Sprachdaten aus dem Spielclient extrahiert wurden. Die Daten selbst gehören Grinding Gear Games. | siehe Repository |
| [PoE2DB](https://poe2db.tw/) | Deutsche und englische Spieltexte zum Abgleich, Belegquelle der Mechanik-Links | öffentlich abrufbare Daten, Quellenangabe |
| [PoE2DB](https://poe2db.tw/us/), Schätzungen von Krakenbul (Prohibited Library) | Geschätzte Mod-Gewichte von 1.0 in der Crafting-Werkbank (`app/poe2_crafting_bench.json.gz`, Tiers mit `"source": "poe2db"`), von uns den Mods des Spielclients zugeordnet | [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/), siehe unten |
| [PoE2Wiki](https://www.poe2wiki.net/) | Belegquelle der Mechanik-Links | Verlinkung |
| [Path of Exile Trade](https://www.pathofexile.com/trade2) | Handelsligen und Handelsdefinitionen | offizielle Schnittstelle |

### Mod-Gewichte der Crafting-Werkbank

Wie wahrscheinlich ein Mod rollt, veröffentlicht Grinding Gear Games nicht, und in den Spieldateien steht es nicht. Die Crafting-Werkbank nutzt dafür die Schätzungen, die PoE2DB für 1.0 zeigt. Sie stammen von Krakenbul (Prohibited Library) und stehen unter der Lizenz Creative Commons Namensnennung – Nicht kommerziell – Weitergabe unter gleichen Bedingungen 3.0 (CC BY-NC-SA 3.0).

- Die Buildschmiede hat die Werte aufbereitet: Sie sind den Mods des Spielclients 1.0 zugeordnet (`tools/import_poe2db_weights.py`). Wo PoE2DB keine Schätzung hat, nutzt die Werkbank andere Werte oder keine.
- Die Lizenz gilt nur für diese Gewichte, also für die Tiers mit `"source": "poe2db"` in `app/poe2_crafting_bench.json.gz`, nicht für die übrigen Daten oder den Code der Buildschmiede. Wer diese Gewichte weitergibt, muss sie unter derselben Lizenz und nicht kommerziell weitergeben.
- Die Werkbank nennt Quelle und Lizenz unter jedem Item, dessen Mod-Pool diese Gewichte enthält.

## Inhalte von Creatorn

| Creator | Inhalt | Quelle |
| --- | --- | --- |
| terence_ | Build „Archon Djinn · Varashta“ mit seinen Varianten | [Mobalytics](https://mobalytics.gg/poe-2/profile/terence-l68q8s/builds/01af72b2-8ac8-47b5-a2b7-9f6657534c63) · [YouTube](https://www.youtube.com/watch?v=VhAG-jEyry8) |
| Terence | Build „Spectral Impale Traps · HC SSF 90“ | [buildschmiede.de](https://buildschmiede.de/builds/terence-%c2%b7-spectral-impale-traps-%c2%b7-hc-ssf-90-%c2%b7-wip/) |

Die Erklärtexte zu den Builds sind eigene Formulierungen der Buildschmiede. Die Originalquellen sind im Guide verlinkt.

## Schriftart

Cinzel steht unter der SIL Open Font License 1.1. Der Lizenztext liegt in [app/fonts/OFL-Cinzel.txt](app/fonts/OFL-Cinzel.txt).

## Texterkennung im Linux-AppImage

Das AppImage enthält Tesseract mit seinen Bibliotheken und liest damit das Runenbuch. Das Runbook startet es als eigenes Programm. Windows, das Linux-Archiv und das AUR-Paket enthalten es nicht: Dort liest Windows selbst oder das Tesseract des Systems.

| Programm | Herkunft | Lizenz |
| --- | --- | --- |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) 4.1.1 | Paket von AlmaLinux 8 | Apache-2.0 |
| Sprachdaten Deutsch und Englisch, [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) 4.1.0 | Projekt Tesseract | Apache-2.0 |
| [Leptonica](http://www.leptonica.org/) 1.76 | Paket von AlmaLinux 8 | BSD-2-Clause |
| giflib, jbigkit, libjpeg-turbo, libpng, libtiff, libwebp, zlib, libgcc, libgomp, libstdc++ | Pakete von AlmaLinux 8 | siehe unten |

Die Lizenztexte aller Teile und ihre genauen Versionen (`packages.txt`) liegen im AppImage unter `usr/share/licenses/tesseract`. Die Bibliotheken sind unverändert aus AlmaLinux 8 übernommen, nur ohne Debug-Daten. jbigkit steht unter der GPL (Version 2 oder neuer), libgcc, libgomp und libstdc++ unter der GPL 3 mit Laufzeit-Ausnahme. Die Quelltexte dieser Pakete stellt AlmaLinux unter [repo.almalinux.org](https://repo.almalinux.org/vault/8/) bereit, auf Anfrage nennen wir das passende Quellpaket.

## Lizenztexte

### Microsoft Edge WebView2 Loader

`app/plattform/WebView2Loader.dll`, unverändert und von Microsoft signiert, nur in der Windows-Fassung.

```
Copyright (C) Microsoft Corporation. All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are
met:

   * Redistributions of source code must retain the above copyright
notice, this list of conditions and the following disclaimer.
   * Redistributions in binary form must reproduce the above
copyright notice, this list of conditions and the following disclaimer
in the documentation and/or other materials provided with the
distribution.
   * The name of Microsoft Corporation, or the names of its contributors
may not be used to endorse or promote products derived from this
software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
"AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR
A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT
LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY
THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
(INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

### Exiled Exchange 2

```
MIT License

Copyright (c) 2020 Alexander Drozdov

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### PathOfExile_Translated

```
MIT License

Copyright (c) 2026 George Wang

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### NeverSink's Item Filter für PoE2

```
MIT License

Copyright (c) 2026 NeverSink

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
