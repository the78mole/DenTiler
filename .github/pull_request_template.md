## Zusammenfassung

<!--
Welches Problem löst dieser Pull Request für den Nutzer? Ein Ergebnis, das
sich in einem Stück prüfen lässt. "Teil von #N" für einen Teilschritt,
"Closes #N" nur, wenn das Issue damit ganz erledigt ist.

Der Titel wird beim Squash-Merge zur Commit-Nachricht und bestimmt die
Version: "feat: ...", "fix: ...", "docs: ..." (siehe CONTRIBUTING.md).
-->

Issue: #

## Vorgehen

<!-- Ursache, gewählte Lösung, wichtige Alternativen. -->

## Anforderungen

<!--
UIDs der umgesetzten oder berührten Anforderungen, z. B. PLA-011, PCB-002.
"Keine" ist in Ordnung. Zu jeder UID der neue STATUS: Umgesetzt (ganze Aussage
erfüllt), Verifiziert (mit Name des Tests) oder weiter Abgestimmt (mit dem,
was fehlt). Neue Anforderungen beginnen mit Vorschlag.
-->

## Screenshot

<!--
Pflicht, wenn sich das Ergebnis der Platzierung ändert: Bauteile einer
Beispielplatine neu platzieren, Bild nach docs/ legen und hier einbinden.
Sinnvoll auch bei Änderungen an der Oberfläche. Sonst den Abschnitt löschen.
-->

## Geprüft

<!-- Befehle und Ergebnisse. Nenne, womit du nicht prüfen konntest. -->

- [ ] `cargo test --locked`
- [ ] `cargo build --locked` und `pytest tests`
- [ ] `cargo fmt --all -- --check` und `cargo clippy --workspace --locked --all-targets -- -D warnings`
- [ ] `strictdoc export . --output-dir output` (bei Änderungen an den Anforderungen oder an `@relation`-Markern)
- [ ] In KiCad geprüft. Version und Betriebssystem:

## Checkliste

- [ ] Der Diff enthält nur die Arbeit dieses Pull Requests, keine Build-Ausgaben und kein Aufräumen nebenbei.
- [ ] Der `STATUS` der betroffenen Anforderungen in `req/sdoc` ist nachgezogen.
- [ ] Neuer Code und neue Tests verweisen mit `@relation(UID, scope=...)` auf ihre Anforderungen (siehe CONTRIBUTING.md).
- [ ] Neues Verhalten und neue Fehlerfälle haben Tests.
- [ ] Das README ist angepasst, wenn sich das Verhalten für Nutzer ändert.
- [ ] Änderungen am Protokoll zwischen Plugin und Kern sind auf beiden Seiten nachgezogen.
- [ ] Kein Code aus Quellen, deren Lizenz nicht zur MIT-Lizenz passt.
