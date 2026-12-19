# Mitmachen bei DenTiler

> 🇬🇧 English version: [CONTRIBUTING.md](CONTRIBUTING.md)

Danke für dein Interesse! Fehlerberichte, Wünsche und Pull Requests sind
willkommen.

## Bevor du anfängst

- Lies die [Anforderungen](https://the78mole.github.io/DenTiler/requirements/). Sie
  beschreiben, was DenTiler können soll. Das Feld `STAGE` zeigt, was
  zum ersten Umfang gehört (`Base`), was bewusst später kommt (`Later`) und
  was erst mit KiCad 11 möglich wird (`KiCad 11`).
  Vielleicht ist deine Idee dort schon geplant.
- Eröffne für alles, was über eine Kleinigkeit hinausgeht, zuerst ein
  [Issue](https://github.com/the78mole/DenTiler/issues) oder eine
  [Diskussion](https://github.com/the78mole/DenTiler/discussions). So
  einigen wir uns auf den Weg, bevor du Zeit investierst.
- Halte jeden Pull Request bei einem Ergebnis, das sich in einem Stück prüfen
  lässt. Trenne Platzierungs-Kern, Oberfläche, Anforderungen und Infrastruktur in
  eine kurze Folge von Pull Requests, wenn sie nicht zusammengehören.
- Die Hauptsprache des Projekts ist Englisch: Anforderungen, Dokumentation,
  Kommentare im Code, Fehlermeldungen, Commit-Nachrichten und Bezeichner. Die
  Dokumente gibt es zusätzlich auf Deutsch (`*_de.md`), die Anforderungen
  tragen ihre deutsche Fassung in einem Kommentar `[DE]`. Wer ein Dokument
  ändert, zieht die deutsche Fassung nach oder nennt im Pull Request, dass sie
  fehlt. Texte der Oberfläche stehen englisch im Code in `_()` und deutsch in
  `plugin/dentiler/locale/de.json`. Issues und Pull Requests auf Deutsch sind
  in Ordnung.

## Branches und Pull Requests

- Zweige von aktuellem `main` ab, nicht von einem Release-Tag.
- Baut ein Pull Request auf einem anderen auf, nenne die Reihenfolge und öffne
  den zweiten erst, wenn der erste gemergt ist. Mehrere Pull Requests, die
  dieselben ungemergten Commits enthalten, lassen sich nicht einzeln prüfen.
- Pull Requests werden per Squash gemergt. Der Titel des Pull Requests wird
  damit zur Commit-Nachricht auf `main`, und aus ihr berechnet der Workflow
  die nächste Version (siehe
  [Versionen und Releases](README_de.md#versionen-und-releases)). Der Titel folgt
  deshalb den Conventional Commits, zum Beispiel
  `feat: keep locked footprints in place` oder
  `fix(core): prevent overlap at the board edge`. `feat:` erhöht die
  mittlere Stelle, `!:` die erste, alles andere die letzte.
- Jeder Merge auf `main` geht ohne weiteren Schritt in ein Release, das der
  Plugin-Manager von KiCad den Nutzern anbietet. Folgen mehrere Merges dicht
  aufeinander, können sie in einem gemeinsamen Release landen. `main` muss
  deshalb immer benutzbar sein.
- Lass bei einem Pull Request aus einem Fork **Allow edits by maintainers**
  eingeschaltet.

## Entwicklungsumgebung

Du brauchst Rust (stable) und Python 3.

```sh
pip install -r requirements-dev.txt
pip install --no-deps -r tests/requirements-kicad.txt
cargo test
cargo build
pytest tests
```

Die Python-Tests des Protokolls starten den gebauten Kern, deshalb steht
`cargo build` vor `pytest`. Fenster mit wxPython gibt es noch nicht. Ihre
Tests laufen später wie bei DiggerRouter mit dem wxPython der Distribution.

Für die Arbeit an den Anforderungen:

```sh
pip install -r req/requirements.txt
strictdoc export . --output-dir output
```

Das [README](README_de.md) beschreibt den Aufbau des Repositorys, das Protokoll
zwischen Plugin und Kern und wie du ein Paket für den Plugin-Manager baust.
Für die Entwicklung ohne Paket zeigt die Umgebungsvariable
`DENTILER_CORE` auf einen selbst gebauten Kern.

## Aufbau, an den sich Änderungen halten

- **Der Platzierungs-Kern kennt KiCad nicht.** Er liest eine JSON-Anfrage von der
  Standardeingabe und antwortet mit JSON. Alles, was mit der IPC-API spricht,
  gehört in das Python-Plugin.
- **Der Kern rechnet in Nanometern mit exakter Ganzzahl-Geometrie,** wie der
  Routing-Kern von DiggerRouter. Keine Gleitkommazahlen für Entscheidungen
  über Abstände oder Überlappungen.
- **Das Protokoll ist eine Schnittstelle.** Eine Änderung an
  [`core/src/protocol.rs`](core/src/protocol.rs) braucht die passende
  Änderung im Plugin und in den Tests im selben Pull Request.
- **Logik ohne Oberfläche bleibt ohne Oberfläche.** Alles, was sich ohne
  wxPython testen lässt, steht außerhalb der Fenster. Die Fenster selbst
  nutzen wxPython wie KiCad.
- **Jede Aktion ist ein Undo-Schritt in KiCad.**

## Anforderungen

Die Anforderungen stehen als StrictDoc-Dokumente in [`req/sdoc`](req/sdoc),
[`req/README_de.md`](req/README_de.md) beschreibt Aufbau, Export und das Ändern im
Browser.

- Nenne im Pull Request die UIDs der Anforderungen, die er umsetzt oder
  berührt (zum Beispiel `PLA-011`, `PCB-002`).
- **Pflege den `STATUS` der betroffenen Anforderungen im selben Pull
  Request.** Die
  [Statistik](https://the78mole.github.io/DenTiler/requirements/choice_statistics.html)
  zeigt sonst einen Stand, der nicht zum Code passt.
  - `Implemented`: Der Code auf `main` erfüllt nach dem Merge die ganze Aussage.
    Ist nur ein Teil erfüllt, bleibt die Anforderung `Agreed`, und der
    Pull Request nennt, was fehlt.
  - `Verified`: Ein automatischer Test im Repository weist die Aussage
    nach. Nenne den Test im Pull Request.
  - Erfüllt eine Änderung eine Anforderung nicht mehr, geht der Status
    zurück auf `Agreed`.
- **Verknüpfe Code und Tests mit den Anforderungen**, und zwar mit einem
  `@relation`-Marker von StrictDoc im Kommentar. Eine UID nur im Fließtext
  eines Kommentars reicht nicht: Erst der Marker lässt die Stelle im Export
  bei der Anforderung erscheinen (Zeile `RELATIONS (File)`) und umgekehrt.
  - Funktion, Methode, Test, in Rust auch Struktur, Feld und Variante: im
    Doc-Kommentar (`///`) oder Docstring
    `@relation(PLA-011, PLA-012, scope=function)`.
  - Python-Klasse: im Docstring `@relation(PLA-041, scope=class)`.
  - Ganze Datei: im Kopfkommentar (`//!`) oder im Docstring des Moduls
    `@relation(PLA-040, scope=file)`.
  - Einzelne Konstante oder einzelnes Attribut in Python: als letzte
    Kommentarzeile davor `# @relation(PLA-023, scope=line)`. Die Zeile
    beginnt mit `# `, nicht mit `#:`, sonst erkennt StrictDoc den Marker
    nicht.
  - `scope=line` gilt nur für die eine Zeile nach dem Marker. Gehören mehrere
    Zeilen dazu (mehrzeiliger Wert, mehrere Konstanten oder Methoden), dann
    klammere sie mit `# @relation(PLA-022, scope=range_start)` davor und
    `# @relation(PLA-022, scope=range_end)` danach.
  - Mehrere UIDs stehen durch Komma und Leerzeichen getrennt in einem Marker.
    Bereiche wie "PLA-020 bis PLA-023" schreibst du aus.
  - Ein Test verweist auf die Anforderung, die er nachweist.
- Verhalten, das keine Anforderung deckt, braucht zuerst eine Anforderung.
  Neue Anforderungen beginnen mit dem Status `Proposed`. Bist du unsicher, in
  welches Dokument sie gehört, nimm `05_proposals.sdoc`. Schreibe sie auf
  Englisch und gib die deutsche Fassung in einem Kommentar mit, der mit
  `[DE]` beginnt.
- Ändere die Aussage einer abgestimmten Anforderung nicht nebenbei. Schlage
  die neue Formulierung im Pull Request vor und begründe sie.
- Führe nach Änderungen an den Anforderungen oder an den Markern
  `strictdoc format .` und `strictdoc export . --output-dir output` aus. Der
  Export bricht bei unbekannten UIDs ab, auch bei solchen in einem
  `@relation`-Marker.

## Prüfen mit KiCad

Geprüft wird vorwiegend mit KiCad 10. KiCad 9 soll weiter funktionieren,
solange das wenig zusätzlichen Code kostet.

- Schalte in den Einstellungen von KiCad unter **Plugins** die Option
  **KiCad-API aktivieren** ein.
- Die Beispielplatinen von KiCad sind die Messlatte. Nach dem Platzieren
  darf der DRC von KiCad für die platzierten Bauteile keine Überlappung und
  keinen Abstandsfehler melden.
- **Ein Pull Request, der das Ergebnis der Platzierung verändert, zeigt in
  der Beschreibung einen Screenshot einer neu platzierten Beispielplatine.**
  Lege das Bild nach `docs/`.
- Testdaten für alles, was eine Platine liest, sollen aus echter Ausgabe von
  KiCad stammen. Von Hand geschriebene Testdaten übersehen, was KiCad
  tatsächlich liefert.

Du brauchst nicht jedes Betriebssystem und jede KiCad-Version. Nenne im Pull
Request, womit du geprüft hast und was du nicht prüfen konntest.

## Checkliste für den Pull Request

Das sind die Befehle, die auch der Workflow ausführt. Laufen sie lokal durch,
sollte der Workflow grün sein:

- `cargo test --locked` läuft durch
- `cargo build --locked` und danach `pytest tests` laufen durch
- bei Änderungen an den Anforderungen oder an `@relation`-Markern:
  `strictdoc export . --output-dir output`

Der Workflow prüft sie noch nicht, erwartet werden sie trotzdem:

- `cargo fmt --all -- --check` ist sauber
- `cargo clippy --workspace --locked --all-targets -- -D warnings` ist sauber

Außerdem:

- Neues Verhalten und neue Fehlerfälle haben Tests.
- README.md und README_de.md sind angepasst, wenn sich das Verhalten für Nutzer ändert.
- Neue Texte der Oberfläche stehen in `_()` und haben eine Übersetzung in
  `plugin/dentiler/locale/de.json`.
- Der Diff enthält nur die Arbeit dieses Pull Requests: keine Build-Ausgaben
  (`target/`, `dist/`, `output/`), keine persönlichen Einstellungen, kein
  Aufräumen nebenbei.
- Die Versionsnummer änderst du nicht von Hand. Sie entsteht beim Bauen.

Erster Pull Request aus einem Fork? Der Workflow wartet dann unter Umständen
auf eine Freigabe. Das ist eine Einstellung von GitHub für neue Mitwirkende
und kein Fehler von dir.

## Lizenz der Beiträge

DenTiler steht unter der [MIT-Lizenz](LICENSE), und Beiträge stehen
ebenfalls unter ihr ("inbound = outbound"). Es gibt keine
Beitragsvereinbarung (CLA). Das Urheberrecht an deinem Beitrag bleibt bei dir.

Mit einem Beitrag bestätigst du, dass du ihn unter der MIT-Lizenz einreichen
darfst. Übernimm keinen Code aus einer Quelle, deren Lizenz nicht zur
MIT-Lizenz passt (zum Beispiel GPL). Das Verhalten eines anderen Werkzeugs
nachzubauen ist in Ordnung, den Code zu übersetzen oder abzuschreiben nicht.

## Sicherheitslücken

Melde Sicherheitslücken nicht als öffentliches Issue, sondern wie in
[SECURITY_de.md](SECURITY_de.md) beschrieben.
