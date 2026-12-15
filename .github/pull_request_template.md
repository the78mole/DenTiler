## Summary

<!--
Which problem does this pull request solve for the user? One result that can
be checked in one piece. "Part of #N" for a partial step, "Closes #N" only if
the issue is completely done with it.

The title becomes the commit message on squash merge and determines the
version: "feat: ...", "fix: ...", "docs: ..." (see CONTRIBUTING.md).
-->

Issue: #

## Approach

<!-- Cause, chosen solution, important alternatives. -->

## Requirements

<!--
UIDs of the implemented or touched requirements, e.g. PLA-011, PCB-002.
"None" is fine. For every UID the new STATUS: Implemented (whole statement
fulfilled), Verified (with the name of the test) or still Agreed (with what is
missing). New requirements start as Proposed.
-->

## Screenshot

<!--
Mandatory if the placement result changes: place the footprints of an example
board again, put the image into docs/ and embed it here. Also useful for
changes to the user interface. Otherwise delete the section.
-->

## Checked

<!-- Commands and results. Name what you could not check. -->

- [ ] `cargo test --locked`
- [ ] `cargo build --locked` and `pytest tests`
- [ ] `cargo fmt --all -- --check` and `cargo clippy --workspace --locked --all-targets -- -D warnings`
- [ ] `strictdoc export . --output-dir output` (for changes to the requirements or to `@relation` markers)
- [ ] Checked in KiCad. Version and operating system:

## Checklist

- [ ] The diff only contains the work of this pull request, no build output and no unrelated cleanup.
- [ ] The `STATUS` of the affected requirements in `req/sdoc` is updated.
- [ ] New code and new tests reference their requirements with `@relation(UID, scope=...)` (see CONTRIBUTING.md).
- [ ] New behaviour and new error cases have tests.
- [ ] README.md and README_de.md are updated if the behaviour for users changes.
- [ ] New user-facing texts are wrapped in `_()` and translated in `plugin/dentiler/locale/de.json`.
- [ ] Changes to the protocol between plugin and core are made on both sides.
- [ ] No code from sources whose license is incompatible with the MIT license.
