# Requirements

> 🇩🇪 Deutsche Fassung: [README_de.md](README_de.md)

The requirements for DenTiler are [StrictDoc](https://github.com/the78mole/strictdoc)
documents in `req/sdoc`.

| File | Content | UIDs |
| --- | --- | --- |
| `01_user_requirements.sdoc` | What the user wants to achieve | `UR-` |
| `02_architecture.sdoc` | Structure of the plugin, supported KiCad versions, language | `ARCH-` |
| `03_pcb_editor.sdoc` | Buttons in the PCB editor | `PCB-` |
| `04_placement.sdoc` | Placing footprints (auto-placer), first draft from DiggerRouter | `PLA-` |
| `05_proposals.sdoc` | Proposals without a topic document, not yet confirmed (currently empty) | `VOR-` |
| `06_delivery.sdoc` | Package for the Plugin Manager, shared PCM repository, project page on GitHub Pages | `BER-` |
| `grammar.sgra` | Grammar shared by all documents | |

Every system requirement references the user requirement it follows from with
a `Parent` relation.

The requirements are written in English. Every requirement carries its German
wording (title, statement, rationale, comments) in a comment starting with
`[DE]`. The UIDs and the document UIDs (such as `DT-SYS-PLA`) kept their
original German-derived prefixes so that existing links stay valid.

The field `STATUS` shows the state of a requirement: `Proposed`, `Agreed`,
`Implemented` or `Verified`. `Implemented` means that the code on `main`
fulfils the whole statement, `Verified` that an automated test proves it.
Every pull request updates the status of the requirements it touches (see
[CONTRIBUTING.md](../CONTRIBUTING.md#requirements)). The field `STAGE` has the
value `Base` if a requirement belongs to the first scope and `Later` if it
deliberately comes later. `KiCad 11` marks requirements that need an interface
that only exists from KiCad 11 on. Every requirement carries the value
explicitly so that the choice statistics count it. The field `ORIGIN` names
the source a requirement is derived from. A confirmed proposal from
`05_proposals.sdoc` moves to the document of its topic with a new UID.

## Generating HTML

StrictDoc comes from the fork `the78mole/strictdoc`. `req/requirements.txt`
pins the commit of the branch `integration/all-features`. The branch combines
`STATIC_EDITING`, the single-file export and `CHOICE_STATISTICS_SCREEN`. The
commands run in the root directory of the repo, where the configuration
`strictdoc_config.py` lives.

```sh
pip install -r req/requirements.txt
strictdoc export . --output-dir output
```

The export is then in `output/html/index.html`.

## Publication

The workflow `Build` publishes the export in two places:

- **GitHub Pages:** every push to `main` publishes the HTML export at
  <https://the78mole.github.io/DenTiler/requirements/>. The
  [overview page](https://the78mole.github.io/DenTiler/) in front of it shows
  the implementation status and the share of requirements referenced in code.
- **Release:** every push to `main` results in a release. It gets the file
  `DenTiler-Requirements-<tag>.html`, which contains the whole export in one
  file. It loads Mermaid, MathJax and PlantUML from the CDN.

For a pull request, the export is attached to the run as artifact
`requirements-html`.

The release file is created locally like this:

```sh
strictdoc export . --output-dir output --formats html-single --html-single-libraries cdn
```

It is then in `output/html-single/DenTiler.html`.

## Editing requirements in the browser

The feature `STATIC_EDITING` is enabled. Readers of the HTML export edit
requirements directly in the browser, without a server:

1. Click the edit button of a node in the document, change fields and save.
2. Enter your name at the bottom right and choose "Export changes as JSON".
3. Upload the JSON file on GitHub to the folder `changes/` ("Add file",
   "Upload files") and create a new branch `changes/<name>` while doing so.

The workflow `StrictDoc` applies the file to the SDoc files, deletes it from
the branch and opens a pull request. The pull request names the result per
node. On a conflict, the affected node stays unchanged. The workflow `Build`
does not start by itself for this pull request. It can be started for the
branch under "Actions", "Build", "Run workflow".

The workflow needs the setting "Allow GitHub Actions to create and approve
pull requests" under "Settings", "Actions", "General".

Locally it works like this:

```sh
strictdoc apply-changes . strictdoc-changes-<name>-<time>.json --dry-run
strictdoc apply-changes . strictdoc-changes-<name>-<time>.json
```

All nodes have a MID in the source file and can therefore be edited. New nodes
get their MID with `strictdoc format .`.

The documents do not use `[DOCUMENT_FROM_FILE]`. The static editor cannot
change nodes from included documents.

## Adding a new requirement

1. Write the requirement in English with the next free UID into the matching
   document. Add the German wording in a comment starting with `[DE]`.
2. Run `strictdoc format .`. The command adds the MID.
3. Run `strictdoc export . --output-dir output`. The command aborts on
   unknown UIDs in relations and links.
