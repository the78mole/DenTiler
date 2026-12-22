# DenTiler

> 🇩🇪 Deutsche Fassung: [README_de.md](README_de.md)

<p align="center"><img src="docs/logo.png" alt="DenTiler logo: a mole with a hard hat placing components on a circuit board" width="320"></p>

[![Build](https://github.com/the78mole/DenTiler/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/the78mole/DenTiler/actions/workflows/build.yml)
[![Release](https://img.shields.io/github/v/release/the78mole/DenTiler?label=release)](https://github.com/the78mole/DenTiler/releases/latest)
[![GitHub Pages](https://img.shields.io/github/deployments/the78mole/DenTiler/github-pages?label=pages)](https://the78mole.github.io/DenTiler/)
[![KiCad PCM](https://img.shields.io/badge/KiCad%20PCM-repository.json-314CB0)](https://the78mole.github.io/KiCAD-Mole-Library/repository.json)
[![KiCad](https://img.shields.io/badge/KiCad-9%20%7C%2010-314CB0)](https://www.kicad.org/)
[![License: MIT](https://img.shields.io/github/license/the78mole/DenTiler)](LICENSE)
[![Renovate](https://img.shields.io/badge/renovate-enabled-brightgreen.svg)](https://renovatebot.com)
[![Sourcery](https://img.shields.io/badge/Sourcery-Reviews-FF7A00)](https://sourcery.ai)

A KiCad plugin that places footprints directly in the PCB editor
(auto-placer): the selected footprints, all footprints not yet placed, or all
unlocked footprints of the board. DenTiler complements the autorouter
[DiggerRouter](https://github.com/the78mole/DiggerRouter) and the KiCad MCP
server [KopperDigger](https://github.com/the78mole/KopperDigger).

**Status:** First working placement core. The action "Place footprints"
places footprints inside the board outline without overlap, respects locked
footprints, keep-out and placement rule areas, height areas and the grid,
and shortens the connections. If allowed, it flips footprints to the other
side. The footprint list sets the allowed side per footprint. Much is still
missing, e.g. the trial run with DiggerRouter. What
DenTiler is meant to do is described in the
[requirements](https://the78mole.github.io/DenTiler/requirements/). The first
draft comes from DiggerRouter
([pull request #42](https://github.com/the78mole/DiggerRouter/pull/42)).

## Installation in KiCad

DenTiler is offered together with the other KiCad plugins by the78mole
(DiggerRouter, KopperDigger) in the shared repository for the Plugin and
Content Manager, maintained in
[KiCAD-Mole-Library](https://github.com/the78mole/KiCAD-Mole-Library):

```text
https://the78mole.github.io/KiCAD-Mole-Library/repository.json
```

If you only want DenTiler, you can add its own repository instead. It
contains the same packages:

```text
https://the78mole.github.io/DenTiler/pcm/repository.json
```

1. Open the **Plugin and Content Manager** in KiCad.
2. Choose **Manage...** and add the address above as a new repository.
3. Select the repository "the78mole KiCad Plugins" (or "DenTiler KiCad
   repository" for its own repository) in the drop-down list.
4. Install **DenTiler** and apply the pending changes.

The plugin needs the IPC API: in the KiCad preferences under **Plugins**,
enable **Enable KiCad API**.

## Placing footprints

The button **Place footprints** in the PCB editor asks which footprints to
place: the selected ones, those not yet placed (courtyard completely outside
the board outline), all unlocked ones, or all unlocked ones each on its own
board. While it runs, a small window shows the progress; **Cancel** stops
it and leaves the board unchanged, and KiCad stays usable meanwhile. The
placement is a single undo step. Afterwards DenTiler reports how
many footprints it moved, which found no room and the wire length and
ratsnest crossings before and after.

What the placement takes into account so far:

- Locked footprints and footprints outside the chosen scope stay where they
  are and are obstacles. Footprints with tracks at their pads stay too.
- Courtyards do not overlap and keep a free spacing; through-hole footprints
  block both sides.
- Rule areas that exclude footprints stay free. Rule areas with a placement
  rule for a schematic sheet or a group get the footprints of that source.
- Footprints that already lie on one of several boards stay on it.
- Height areas: closed shapes on the user layers `DT.MaxH.Top` and
  `DT.MaxH.Bot` with a text such as `3mm` inside; the height of a footprint
  comes from its field `DT_Height`. Footprints without height stay out of
  height areas. The leads of through-hole footprints must fit under the
  height areas of the other side (setting `lead_length`, 1.5 mm).
- Origins on the grid, rotation in steps of 90 degrees.
- Sides: by default every footprint stays on its side. In the settings you
  can allow flipping SMD footprints and choose a preferred side (top by
  default); a footprint goes to the other side only if that is clearly
  better. The footprint field `DT_Side` (`top`, `bottom` or `both`) fixes
  the side of a single footprint and is the only way to let a through-hole
  footprint change sides. Flipping needs KiCad 10.0.6 or later.

The button **Settings...** in the window of **Place footprints**, or the
action **DenTiler settings** (Tools > External Plugins), opens the settings
window: grid, rotation step, spacing, time limit, random seed, lead length,
the weights, flipping, the preferred side and the language. It writes them to the section `placement` of `dentiler.json`
(see [Language](#language)). You can also edit the file by hand; all entries
are optional:

```json
{"placement": {"grid": 0.5, "rotation_step": 90, "spacing": 0.5, "time_limit": 10,
               "seed": 1, "weights": {"wirelength": 1, "grouping": 0.3, "side": 10},
               "flip": false, "preferred_side": "top", "lead_length": 1.5}}
```

`grid` and `spacing` in mm, `rotation_step` in degrees (0 forbids rotating),
`time_limit` in seconds.

## Footprint list

The button **Footprint list** shows all footprints of the board with
reference, value, side, locked, through-hole, allowed side, height
(`DT_Height`) and sheet. On boards with height areas, footprints without
`DT_Height` are red: the placement keeps them out of every height area.

- **Allowed side of the selected footprints** writes the field `DT_Side`
  (as in the settings, top only, bottom only, both sides) in one undo step.
- **Place by hand** (or double click) hangs the footprint at the mouse
  pointer in the PCB editor: click to drop it, Escape to cancel.
- The list opens with the footprints selected in the PCB editor. **Take
  over editor selection** fetches that selection again, **Select all** and
  **Select none** do what they say (all means all the filter shows).
- **Place selected** places the selected footprints like **Place
  footprints**. The list stays open and shows the board afterwards.
- Right click offers the same commands; the filter searches reference,
  value and sheet.

![Footprint list](docs/footprint-list.png)

## Language

DenTiler speaks English and German. Without further settings it follows the
language chosen in KiCad under **Preferences > Language**. If KiCad is set to
"Default", the language of the operating system applies. For any other
language DenTiler shows the English texts.

You can switch the language independently of KiCad in the settings window
(see [Placing footprints](#placing-footprints)), with the environment
variable `DENTILER_LANGUAGE` (`en`, `de` or `auto`) or with a file
`dentiler.json` in the KiCad configuration directory (next to the version
folder, e.g. `~/.config/kicad/dentiler.json`, on Windows
`%APPDATA%\kicad\dentiler.json`, on macOS
`~/Library/Preferences/kicad/dentiler.json`):

```json
{"language": "en"}
```

The action "DenTiler" shows the language in use in the line `Language`.
Translations live in [`plugin/dentiler/locale`](plugin/dentiler/locale); a new
language needs only a new catalog file there.

## Layout

| Path | Content |
| --- | --- |
| [`plugin`](plugin) | Python plugin for the IPC API, becomes `plugins/` in the package |
| [`core`](core) | Placement core `dentiler-core` in Rust |
| [`pcm`](pcm) | Metadata and icon for the Plugin Manager |
| [`tools/build_pcm.py`](tools/build_pcm.py) | Builds package, `packages.json` and `repository.json` |
| [`tools/build_site.py`](tools/build_site.py) | Builds the overview page for GitHub Pages |
| [`req`](req) | Requirements as StrictDoc documents |
| [`tests`](tests) | Python tests for plugin and tools |

## Plugin and placement core

The plugin reads the board via the KiCad IPC API (`kicad-python`) and passes
the task to the core as JSON. The core is a program of its own written in Rust
and does not know KiCad. The package contains it for Linux (x86_64, aarch64),
Windows (x86_64) and macOS (Intel and Apple Silicon). The plugin picks the
core of the running platform at start.

```sh
dentiler-core --version
echo '{"schema": 2, "command": "ping"}' | dentiler-core run
```

The command `place` takes the board in the format of the board model
[digger-board](https://github.com/the78mole/DiggerRouter/tree/digger-board/v0.1.0/board),
which DenTiler shares with DiggerRouter (ARCH-003): nanometres, board
coordinates, copper layers, pads, copper zones and board edge. Next to it in the
same object come what only placement needs: footprints with courtyard and the
IDs of their pads, rule areas and height areas. It returns the new positions
in millimetres, see [`core/src/input.rs`](core/src/input.rs) and
[`core/src/placer.rs`](core/src/placer.rs).

## Versions and releases

Every push to `main` results in a new version. The workflow
[`Build`](.github/workflows/build.yml) computes it with
[`paulhatch/semantic-version`](https://github.com/PaulHatch/semantic-version)
from the commit messages since the last tag:

| Commit message | Effect | Example |
| --- | --- | --- |
| contains `!:` or `BREAKING CHANGE:` | first number | 1.4.2 becomes 2.0.0 |
| contains `feat:` or `feat(scope):` | middle number | 1.4.2 becomes 1.5.0 |
| anything else | last number | 1.4.2 becomes 1.4.3 |

The workflow sets the tag `v<version>`, creates a release and republishes
GitHub Pages:

- **Release:** `DenTiler-<version>-pcm.zip` (package for the Plugin Manager),
  `pcm-version.json` (address, size and SHA-256 of the package) and
  `DenTiler-Requirements-v<version>.html` (requirements in one file).
- **GitHub Pages:** the [overview page](https://the78mole.github.io/DenTiler/)
  at the root and the project's own PCM repository under `/pcm/`.
- **Shared PCM repository:** after the release, the workflow triggers the sync
  in KiCAD-Mole-Library if the secret `PCM_REPOSITORY_DISPATCH_TOKEN` is set.
  Otherwise the new version appears there within 6 hours.

For a pull request the workflow builds everything and checks the files against
the KiCad schemas, but publishes nothing. The package is attached to the run
as artifact `pcm-package`, the overview page as artifact `site`.

### Overview page

The start page on GitHub Pages shows key figures on tiles: implementation
status of the requirements, link to the code, tests and test coverage for Rust
and Python. Every tile leads to the details. The key figures are also
available in `/metrics.json`.

## Building locally

```sh
pip install -r requirements-dev.txt
pip install --no-deps -r tests/requirements-kicad.txt
cargo test
cargo build
pytest tests

# Build and package the core for your own platform (here Linux x86_64)
cargo build --release
mkdir -p dist/core/linux-x86_64
cp target/release/dentiler-core dist/core/linux-x86_64/
python tools/build_pcm.py package --version 0.0.0 --core-dir dist/core --allow-missing-platforms
```

The ZIP in `dist` can be installed in the Plugin Manager with **Install from
File...**. For development without a package, the environment variable
`DENTILER_CORE` points to a core you built yourself.

## Requirements

The requirements are StrictDoc documents in [`req/sdoc`](req/sdoc).
[`req/README.md`](req/README.md) describes the export and editing in the
browser. The current state of `main` is published at
<https://the78mole.github.io/DenTiler/requirements/>.

## Contributing

Bug reports, feature requests and pull requests are welcome.
[CONTRIBUTING.md](CONTRIBUTING.md) describes the workflow, the development
environment and the checklist for pull requests. Please report security
vulnerabilities as described in [SECURITY.md](SECURITY.md).

## License

DenTiler is licensed under the [MIT License](LICENSE).
