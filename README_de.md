# DenTiler

> 🇬🇧 English version: [README.md](README.md)

<p align="center"><img src="docs/logo.png" alt="Logo von DenTiler: ein Maulwurf mit Bauhelm setzt Bauteile auf eine Platine" width="320"></p>

[![Build](https://github.com/the78mole/DenTiler/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/the78mole/DenTiler/actions/workflows/build.yml)
[![Release](https://img.shields.io/github/v/release/the78mole/DenTiler?label=release)](https://github.com/the78mole/DenTiler/releases/latest)
[![GitHub Pages](https://img.shields.io/github/deployments/the78mole/DenTiler/github-pages?label=pages)](https://the78mole.github.io/DenTiler/)
[![KiCad PCM](https://img.shields.io/badge/KiCad%20PCM-repository.json-314CB0)](https://the78mole.github.io/KiCAD-Mole-Library/repository.json)
[![KiCad](https://img.shields.io/badge/KiCad-9%20%7C%2010-314CB0)](https://www.kicad.org/)
[![License: MIT](https://img.shields.io/github/license/the78mole/DenTiler)](LICENSE)
[![Renovate](https://img.shields.io/badge/renovate-enabled-brightgreen.svg)](https://renovatebot.com)
[![Sourcery](https://img.shields.io/badge/Sourcery-Reviews-FF7A00)](https://sourcery.ai)

Ein Plugin für KiCad, das Bauteile direkt im PCB-Editor platziert
(Auto-Placer): die ausgewählten Bauteile, alle noch nicht platzierten Bauteile
oder alle nicht gesperrten Bauteile der Platine. DenTiler ergänzt den
Autorouter [DiggerRouter](https://github.com/the78mole/DiggerRouter) und den
KiCad-MCP-Server [KopperDigger](https://github.com/the78mole/KopperDigger).

**Stand:** Erster lauffähiger Platzierungs-Kern. Die Aktion "Place
footprints" platziert Bauteile überlappungsfrei innerhalb der Platinenkontur,
beachtet gesperrte Bauteile, Sperr- und Platzierungsregelflächen,
Höhenbereiche und das Raster und verkürzt die Verbindungen. Wenn erlaubt,
wendet sie Bauteile auf die andere Seite. Die Bauteilliste legt die erlaubte
Seite je Bauteil fest. Vieles fehlt noch, etwa der Probelauf mit
DiggerRouter. Was DenTiler können soll, beschreiben die
[Anforderungen](https://the78mole.github.io/DenTiler/requirements/). Der erste
Entwurf stammt aus DiggerRouter
([Pull Request #42](https://github.com/the78mole/DiggerRouter/pull/42)).

## Installation in KiCad

DenTiler wird zusammen mit den anderen KiCad-Plugins von the78mole
(DiggerRouter, KopperDigger) im gemeinsamen Repository für den Plugin-Manager
angeboten, gepflegt in
[KiCAD-Mole-Library](https://github.com/the78mole/KiCAD-Mole-Library):

```text
https://the78mole.github.io/KiCAD-Mole-Library/repository.json
```

Wer nur DenTiler möchte, kann auch das eigene Repository eintragen. Es enthält
dieselben Pakete:

```text
https://the78mole.github.io/DenTiler/pcm/repository.json
```

1. In KiCad den **Plugin- und Inhaltsmanager** öffnen.
2. **Verwalten...** wählen und die Adresse oben als neues Repository
   eintragen.
3. Das Repository "the78mole KiCad Plugins" (bzw. beim eigenen Repository
   "DenTiler KiCad repository") in der Auswahlliste wählen.
4. **DenTiler** installieren und die Änderungen anwenden.

Das Plugin braucht die IPC-API: In den Einstellungen von KiCad unter
**Plugins** die Option **KiCad-API aktivieren** einschalten.

## Bauteile platzieren

Der Button **Place footprints** im PCB-Editor fragt, welche Bauteile
DenTiler platzieren soll: die ausgewählten, die noch nicht platzierten
(Courtyard vollständig außerhalb der Platinenkontur), alle nicht gesperrten
oder alle nicht gesperrten jeweils auf ihrer Platine. Während sie läuft,
zeigt ein kleines Fenster den Fortschritt; **Abbrechen** beendet sie und
lässt die Platine unverändert, KiCad bleibt währenddessen bedienbar. Die
Platzierung ist ein einziger Undo-Schritt. Danach meldet DenTiler, wie viele Bauteile es
verschoben hat, für welche es keinen Platz fand, und Leitungslänge und
Kreuzungen der Luftlinien vorher und nachher.

Was die Platzierung bisher berücksichtigt:

- Gesperrte Bauteile und Bauteile außerhalb des gewählten Umfangs bleiben an
  ihrem Platz und sind Hindernisse. Bauteile mit Leiterbahnen an ihren Pads
  bleiben ebenfalls.
- Courtyards überlappen nicht und halten einen freien Abstand;
  Durchsteckbauteile belegen beide Seiten.
- Regelflächen, die Footprints ausschließen, bleiben frei. Regelflächen mit
  Platzierungsregel für ein Schaltplanblatt oder eine Gruppe bekommen die
  Bauteile dieser Quelle.
- Bauteile, die schon auf einer von mehreren Platinen liegen, bleiben dort.
- Höhenbereiche: geschlossene Flächen auf den Benutzerlagen `DT.MaxH.Top` und
  `DT.MaxH.Bot` mit einem Text wie `3mm` darin; die Höhe eines Bauteils
  steht in seinem Feld `DT_Height`. Bauteile ohne Höhe bleiben aus
  Höhenbereichen heraus. Die Beinchen von Durchsteckbauteilen müssen unter
  die Höhenbereiche der Gegenseite passen (Einstellung `lead_length`, 1,5 mm).
- Ursprung auf dem Raster, Drehung in Schritten von 90 Grad.
- Seiten: In der Voreinstellung bleibt jedes Bauteil auf seiner Seite. In den
  Einstellungen lässt sich das Wenden von SMD-Bauteilen erlauben und eine
  Vorzugsseite wählen (voreingestellt oben); auf die andere Seite kommt ein
  Bauteil nur, wenn es dort deutlich besser ist. Das Footprint-Feld
  `DT_Side` (`top`, `bottom` oder `both`) legt die Seite eines einzelnen
  Bauteils fest und ist der einzige Weg, ein Durchsteckbauteil die Seite
  wechseln zu lassen. Wenden geht erst ab KiCad 10.0.6.

Der Knopf **Einstellungen...** im Fenster von **Place footprints** oder die
Aktion **DenTiler settings** (Werkzeuge > Externe Plugins) öffnet das
Einstellungsfenster: Raster, Drehschritt, Abstand, Zeitlimit, Startwert für
Zufall, Beinchenlänge, die Gewichte, das Wenden, die Vorzugsseite und die
Sprache. Es schreibt sie in den Abschnitt
`placement` von `dentiler.json` (siehe [Sprache](#sprache)). Die Datei lässt
sich auch von Hand bearbeiten; alle Einträge sind optional:

```json
{"placement": {"grid": 0.5, "rotation_step": 90, "spacing": 0.5, "time_limit": 10,
               "seed": 1, "weights": {"wirelength": 1, "grouping": 0.3, "side": 10},
               "flip": false, "preferred_side": "top", "lead_length": 1.5}}
```

`grid` und `spacing` in mm, `rotation_step` in Grad (0 verbietet das Drehen),
`time_limit` in Sekunden.

## Bauteilliste

Der Knopf **Footprint list** zeigt alle Bauteile der Platine mit Referenz,
Wert, Seite, gesperrt, Durchsteck, erlaubter Seite, Höhe (`DT_Height`) und
Blatt. Auf Platinen mit Höhenbereichen sind Bauteile ohne `DT_Height` rot:
Die Platzierung hält sie aus allen Höhenbereichen heraus.

- **Erlaubte Seite der ausgewählten Bauteile** schreibt das Feld `DT_Side`
  (wie in den Einstellungen, nur Oberseite, nur Unterseite, beide Seiten) in
  einem Undo-Schritt.
- **Von Hand setzen** (oder Doppelklick) hängt das Bauteil im PCB-Editor an
  den Mauszeiger: Klick setzt es ab, Escape bricht ab.
- Die Liste öffnet sich mit den im PCB-Editor ausgewählten Bauteilen.
  **Editorauswahl übernehmen** holt diese Auswahl erneut, **Alles
  auswählen** und **Nichts auswählen** tun, was sie sagen (alles heißt alles,
  was der Filter zeigt).
- **Ausgewählte platzieren** platziert die ausgewählten Bauteile wie
  **Place footprints**. Die Liste bleibt offen und zeigt danach die Platine.
- Rechtsklick bietet dieselben Befehle; der Filter sucht in Referenz, Wert
  und Blatt.

![Bauteilliste](docs/footprint-list.png)

## Sprache

DenTiler spricht Englisch und Deutsch. Ohne weitere Einstellung folgt es der
Sprache, die in KiCad unter **Einstellungen > Sprache** gewählt ist. Steht
KiCad auf "Standard", gilt die Sprache des Betriebssystems. Für jede andere
Sprache zeigt DenTiler die englischen Texte.

Die Sprache lässt sich unabhängig von KiCad umschalten: im
Einstellungsfenster (siehe [Bauteile platzieren](#bauteile-platzieren)), mit
der Umgebungsvariablen `DENTILER_LANGUAGE` (`de`, `en` oder `auto`) oder mit
einer Datei `dentiler.json` im Konfigurationsverzeichnis von KiCad (neben dem
Ordner der Version, etwa `~/.config/kicad/dentiler.json`, unter Windows
`%APPDATA%\kicad\dentiler.json`, unter macOS
`~/Library/Preferences/kicad/dentiler.json`):

```json
{"language": "de"}
```

Die Aktion "DenTiler" zeigt in der Zeile `Sprache`, welche Sprache gilt.
Übersetzungen liegen in [`plugin/dentiler/locale`](plugin/dentiler/locale).

## Aufbau

| Pfad | Inhalt |
| --- | --- |
| [`plugin`](plugin) | Python-Plugin für die IPC-API, wird im Paket zu `plugins/` |
| [`core`](core) | Platzierungs-Kern `dentiler-core` in Rust |
| [`pcm`](pcm) | Metadaten und Icon für den Plugin-Manager |
| [`tools/build_pcm.py`](tools/build_pcm.py) | Baut Paket, `packages.json` und `repository.json` |
| [`tools/build_site.py`](tools/build_site.py) | Baut die Übersichtsseite für GitHub Pages |
| [`req`](req) | Anforderungen als StrictDoc-Dokumente |
| [`tests`](tests) | Python-Tests für Plugin und Werkzeuge |

## Plugin und Platzierungs-Kern

Das Plugin liest die Platine über die IPC-API von KiCad (`kicad-python`) und
übergibt die Aufgabe als JSON an den Kern. Der Kern ist ein eigenes Programm
in Rust und kennt KiCad nicht. Das Paket enthält ihn für Linux (x86_64,
aarch64), Windows (x86_64) und macOS (Intel und Apple Silicon). Das Plugin
wählt beim Start den Kern der laufenden Plattform.

```sh
dentiler-core --version
echo '{"schema": 2, "command": "ping"}' | dentiler-core run
```

Der Befehl `place` nimmt die Platine im Format des Platinenmodells
[digger-board](https://github.com/the78mole/DiggerRouter/tree/digger-board/v0.1.1/board)
entgegen, das DenTiler mit DiggerRouter teilt (ARCH-003): Nanometer,
Platinenkoordinaten, Kupferlagen, Pads, Kupferflächen und Platinenkontur.
Daneben im selben Objekt steht, was nur die Platzierung braucht: Bauteile mit
Courtyard und den IDs ihrer Pads, Regelflächen und Höhenbereiche. Er liefert
die neuen Positionen in Millimetern, siehe
[`core/src/input.rs`](core/src/input.rs) und
[`core/src/placer.rs`](core/src/placer.rs).

## Versionen und Releases

Jeder Push auf `main` ergibt eine neue Version. Der Workflow
[`Build`](.github/workflows/build.yml) berechnet sie mit
[`paulhatch/semantic-version`](https://github.com/PaulHatch/semantic-version)
aus den Commit-Nachrichten seit dem letzten Tag:

| Commit-Nachricht | Wirkung | Beispiel |
| --- | --- | --- |
| enthält `!:` oder `BREAKING CHANGE:` | erste Stelle | 1.4.2 wird 2.0.0 |
| enthält `feat:` oder `feat(bereich):` | mittlere Stelle | 1.4.2 wird 1.5.0 |
| alles andere | letzte Stelle | 1.4.2 wird 1.4.3 |

Der Workflow setzt den Tag `v<version>`, legt ein Release an und veröffentlicht
GitHub Pages neu:

- **Release:** `DenTiler-<version>-pcm.zip` (Paket für den Plugin-Manager),
  `pcm-version.json` (Adresse, Größe und SHA-256 des Pakets) und
  `DenTiler-Requirements-v<version>.html` (Anforderungen in einer Datei).
- **GitHub Pages:** die [Übersichtsseite](https://the78mole.github.io/DenTiler/)
  im Wurzelverzeichnis und das eigene PCM-Repository unter `/pcm/`.
- **Gemeinsames PCM-Repository:** Nach dem Release stößt der Workflow den
  Abgleich in KiCAD-Mole-Library an, wenn das Secret
  `PCM_REPOSITORY_DISPATCH_TOKEN` gesetzt ist. Sonst erscheint die neue
  Version dort spätestens nach 6 Stunden.

Bei einem Pull Request baut der Workflow alles und prüft die Dateien gegen die
Schemas von KiCad, veröffentlicht aber nichts. Das Paket hängt als Artefakt
`pcm-package` am Lauf, die Übersichtsseite als Artefakt `site`.

### Übersichtsseite

Die Startseite von GitHub Pages zeigt Kennzahlen auf Kacheln: Stand der
Umsetzung der Anforderungen, Verknüpfung mit dem Code, Tests und die
Test-Coverage für Rust und Python. Jede Kachel führt zu den Einzelheiten. Die
Kennzahlen stehen auch in `/metrics.json`.

## Lokal bauen

```sh
pip install -r requirements-dev.txt
pip install --no-deps -r tests/requirements-kicad.txt
cargo test
cargo build
pytest tests

# Kern für die eigene Plattform bauen und paketieren (hier Linux x86_64)
cargo build --release
mkdir -p dist/core/linux-x86_64
cp target/release/dentiler-core dist/core/linux-x86_64/
python tools/build_pcm.py package --version 0.0.0 --core-dir dist/core --allow-missing-platforms
```

Das ZIP in `dist` lässt sich im Plugin-Manager mit **Aus ZIP-Datei
installieren...** einspielen. Für die Entwicklung ohne Paket zeigt die
Umgebungsvariable `DENTILER_CORE` auf einen selbst gebauten Kern.

## Anforderungen

Die Anforderungen stehen als StrictDoc-Dokumente in [`req/sdoc`](req/sdoc).
[`req/README_de.md`](req/README_de.md) beschreibt den Export und das Ändern im
Browser. Der aktuelle Stand von `main` ist unter
<https://the78mole.github.io/DenTiler/requirements/> veröffentlicht.

## Mitmachen

Fehlerberichte, Wünsche und Pull Requests sind willkommen.
[CONTRIBUTING_de.md](CONTRIBUTING_de.md) beschreibt den Ablauf, die
Entwicklungsumgebung und die Checkliste für Pull Requests. Sicherheitslücken
bitte wie in [SECURITY_de.md](SECURITY_de.md) beschrieben melden.

## Lizenz

DenTiler steht unter der [MIT-Lizenz](LICENSE).
