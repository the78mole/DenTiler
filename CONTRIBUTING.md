# Contributing to DenTiler

> 🇩🇪 Deutsche Fassung: [CONTRIBUTING_de.md](CONTRIBUTING_de.md)

Thank you for your interest! Bug reports, feature requests and pull requests
are welcome.

## Before you start

- Read the [requirements](https://the78mole.github.io/DenTiler/requirements/).
  They describe what DenTiler is meant to do. The field `STAGE` shows what
  belongs to the first scope (`Base`), what deliberately comes later
  (`Later`) and what only becomes possible with KiCad 11 (`KiCad 11`).
  Your idea may already be planned there.
- For anything beyond a small fix, open an
  [issue](https://github.com/the78mole/DenTiler/issues) or a
  [discussion](https://github.com/the78mole/DenTiler/discussions) first. That
  way we agree on the approach before you invest time.
- Keep every pull request to one result that can be checked in one piece.
  Split placement core, user interface, requirements and infrastructure into a
  short series of pull requests if they do not belong together.
- The primary language of the project is English: requirements,
  documentation, code comments, error messages, commit messages and
  identifiers. The documents also exist in German (`*_de.md`), and the
  requirements carry their German wording in a comment starting with `[DE]`.
  If you change a document, update the German version too or say in the pull
  request that it is missing. User interface texts are written in English
  inside `_()` in the code and translated in
  `plugin/dentiler/locale/de.json`. Issues and pull requests in German are
  fine.

## Branches and pull requests

- Branch off the current `main`, not off a release tag.
- If a pull request builds on another one, state the order and open the second
  only after the first is merged. Several pull requests containing the same
  unmerged commits cannot be reviewed individually.
- Pull requests are squash-merged. The pull request title thus becomes the
  commit message on `main`, and the workflow computes the next version from it
  (see [Versions and releases](README.md#versions-and-releases)). The title
  therefore follows Conventional Commits, for example
  `feat: keep locked footprints in place` or
  `fix(core): prevent overlap at the board edge`. `feat:` bumps the middle
  number, `!:` the first, everything else the last.
- Every merge to `main` goes into a release without any further step, and the
  KiCad Plugin Manager offers it to users. Merges in quick succession may end
  up in one release. `main` must therefore always be usable.
- For a pull request from a fork, keep **Allow edits by maintainers** enabled.

## Development environment

You need Rust (stable) and Python 3.

```sh
pip install -r requirements-dev.txt
pip install --no-deps -r tests/requirements-kicad.txt
cargo test
cargo build
pytest tests
```

The Python protocol tests start the built core, so `cargo build` comes before
`pytest`. There are no wxPython windows yet. Their tests will later run with
the wxPython of the distribution, as in DiggerRouter.

For working on the requirements:

```sh
pip install -r req/requirements.txt
strictdoc export . --output-dir output
```

The [README](README.md) describes the layout of the repository, the protocol
between plugin and core and how to build a package for the Plugin Manager.
For development without a package, the environment variable `DENTILER_CORE`
points to a core you built yourself.

## Architecture rules for changes

- **The placement core does not know KiCad.** It reads a JSON request from
  standard input and answers with JSON. Everything that talks to the IPC API
  belongs in the Python plugin.
- **The core computes in nanometres with exact integer geometry,** like the
  routing core of DiggerRouter. No floating point for decisions about
  clearances or overlaps.
- **The protocol is an interface.** A change to
  [`core/src/protocol.rs`](core/src/protocol.rs) needs the matching change in
  the plugin and in the tests in the same pull request.
- **Logic without UI stays without UI.** Everything that can be tested
  without wxPython lives outside the windows. The windows themselves use
  wxPython, like KiCad.
- **Every action is one undo step in KiCad.**
- **User-facing texts are translatable.** Write them in English inside `_()`
  from `dentiler.i18n` and add the German translation to
  `plugin/dentiler/locale/de.json`. Use named placeholders with
  `.format(...)` instead of f-strings so that the text stays the same for the
  lookup. `tests/test_i18n.py` fails if a translation is missing.

## Requirements

The requirements are StrictDoc documents in [`req/sdoc`](req/sdoc);
[`req/README.md`](req/README.md) describes structure, export and editing in
the browser.

- Name the UIDs of the requirements the pull request implements or touches
  (for example `PLA-011`, `PCB-002`).
- **Update the `STATUS` of the affected requirements in the same pull
  request.** Otherwise the
  [statistics](https://the78mole.github.io/DenTiler/requirements/choice_statistics.html)
  show a state that does not match the code.
  - `Implemented`: after the merge, the code on `main` fulfils the whole
    statement. If only part is fulfilled, the requirement stays `Agreed`, and
    the pull request names what is missing.
  - `Verified`: an automated test in the repository proves the statement.
    Name the test in the pull request.
  - If a change no longer fulfils a requirement, the status goes back to
    `Agreed`.
- **Link code and tests to the requirements** with a StrictDoc `@relation`
  marker in a comment. A UID only in the prose of a comment is not enough:
  only the marker makes the location appear at the requirement in the export
  (row `RELATIONS (File)`) and vice versa.
  - Function, method, test, in Rust also struct, field and variant: in the doc
    comment (`///`) or docstring
    `@relation(PLA-011, PLA-012, scope=function)`.
  - Python class: in the docstring `@relation(PLA-041, scope=class)`.
  - Whole file: in the header comment (`//!`) or the module docstring
    `@relation(PLA-040, scope=file)`.
  - Single constant or attribute in Python: as the last comment line before it
    `# @relation(PLA-023, scope=line)`. The line starts with `# `, not with
    `#:`, otherwise StrictDoc does not recognise the marker.
  - `scope=line` only applies to the one line after the marker. If several
    lines belong to it (multi-line value, several constants or methods),
    enclose them with `# @relation(PLA-022, scope=range_start)` before and
    `# @relation(PLA-022, scope=range_end)` after.
  - Several UIDs go into one marker, separated by comma and space. Write out
    ranges such as "PLA-020 to PLA-023".
  - A test references the requirement it proves.
- Behaviour not covered by a requirement needs a requirement first. New
  requirements start with the status `Proposed`. If you are unsure which
  document it belongs to, use `05_proposals.sdoc`. Write it in English and,
  if you can, add the German wording in a comment starting with `[DE]`.
- Do not change the statement of an agreed requirement in passing. Propose
  the new wording in the pull request and give reasons.
- After changes to the requirements or the markers, run `strictdoc format .`
  and `strictdoc export . --output-dir output`. The export aborts on unknown
  UIDs, including those in an `@relation` marker.

## Testing with KiCad

Testing is mainly done with KiCad 10. KiCad 9 should keep working as long as
that costs little additional code.

- In the KiCad preferences under **Plugins**, enable **Enable KiCad API**.
- The KiCad demo boards are the benchmark. After placing, the KiCad DRC must
  not report any overlap or clearance error for the placed footprints.
- **A pull request that changes the placement result shows a screenshot of a
  freshly placed demo board in its description.** Put the image into `docs/`.
- Test data for anything that reads a board should come from real KiCad
  output. Hand-written test data misses what KiCad actually delivers.

You do not need every operating system and every KiCad version. Say in the
pull request what you tested with and what you could not test.

## Pull request checklist

These are the commands the workflow runs as well. If they pass locally, the
workflow should be green:

- `cargo test --locked` passes
- `cargo build --locked` and then `pytest tests` pass
- for changes to the requirements or to `@relation` markers:
  `strictdoc export . --output-dir output`

The workflow does not check these yet, but they are expected anyway:

- `cargo fmt --all -- --check` is clean
- `cargo clippy --workspace --locked --all-targets -- -D warnings` is clean

Also:

- New behaviour and new error cases have tests.
- README.md and README_de.md are updated if the behaviour for users changes.
- New user interface texts are wrapped in `_()` and have a translation in
  `plugin/dentiler/locale/de.json`.
- The diff only contains the work of this pull request: no build output
  (`target/`, `dist/`, `output/`), no personal settings, no unrelated cleanup.
- Do not change the version number by hand. It is set at build time.

First pull request from a fork? The workflow may then wait for approval. That
is a GitHub setting for new contributors and not a mistake on your side.

## License of contributions

DenTiler is licensed under the [MIT License](LICENSE), and contributions are
licensed under it as well ("inbound = outbound"). There is no contributor
license agreement (CLA). You keep the copyright of your contribution.

By contributing you confirm that you may submit it under the MIT License. Do
not take code from a source whose license is incompatible with the MIT
License (for example GPL). Re-creating the behaviour of another tool is fine;
translating or copying its code is not.

## Security vulnerabilities

Do not report security vulnerabilities as a public issue, but as described in
[SECURITY.md](SECURITY.md).
