"""Tests for ``tools/build_site.py`` (overview page for GitHub Pages)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_site  # noqa: E402

# Assembled so that StrictDoc does not take this file for a reference.
MARKER = "@" + "relation"

SDOC = """[DOCUMENT]
TITLE: Test

[REQUIREMENT]
UID: T-001
STATUS: Verified
STAGE: Base
TITLE: One
STATEMENT: >>>
STATUS: Agreed is only in the text.
<<<

[REQUIREMENT]
UID: T-002
STATUS: Implemented
STAGE: Base
TITLE: Two

[REQUIREMENT]
UID: T-003
STATUS: Agreed
STAGE: Base
TITLE: Three

[REQUIREMENT]
UID: T-004
STATUS: Agreed
STAGE: Later
TITLE: Four
"""

JUNIT = """<?xml version="1.0"?>
<testsuites><testsuite name="x">
<testcase classname="a" name="good" time="0.5"/>
<testcase classname="a" name="bad" time="0.1"><failure message="1 != 2">trace &lt;here&gt;</failure></testcase>
<testcase classname="b" name="off" time="0"><skipped message="no wx"/></testcase>
</testsuite></testsuites>
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A small repository with requirements, code and export."""
    (tmp_path / "req" / "sdoc").mkdir(parents=True)
    (tmp_path / "req" / "sdoc" / "01.sdoc").write_text(SDOC, encoding="utf-8")
    (tmp_path / "core" / "src").mkdir(parents=True)
    (tmp_path / "core" / "src" / "lib.rs").write_text(
        f"//! {MARKER}(T-001, T-003, scope=file)\n", encoding="utf-8"
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "x.py").write_text(f"# {MARKER}(T-002, scope=file)\n", encoding="utf-8")
    export = tmp_path / "export"
    (export / "_static").mkdir(parents=True)
    for name in ("index.html", "choice_statistics.html", "_static/base.css"):
        (export / name).write_text(name, encoding="utf-8")
    return tmp_path


def build(repo: Path, *extra: str) -> Path:
    out = repo / "site"
    build_site.main(
        ["--root", str(repo), "--strictdoc", str(repo / "export"), "--out", str(out),
         "--version", "1.2.3", "--commit", "abcdef0123", "--date", "today", *extra]
    )
    return out


def test_requirements_are_counted_by_status_and_stage(repo: Path) -> None:
    """@relation(BER-021, scope=function)"""
    metrics = json.loads((build(repo) / "metrics.json").read_text(encoding="utf-8"))
    req = metrics["requirements"]
    assert req["all"]["total"] == 4
    assert req["all"]["by_status"] == {"Verified": 1, "Implemented": 1, "Agreed": 2, "Proposed": 0}
    assert req["base"]["total"] == 3
    assert req["base"]["done"] == 2


def test_references_count_only_from_the_source_paths(repo: Path) -> None:
    """@relation(BER-021, scope=function)"""
    # T-002 is only in docs/, which StrictDoc does not scan.
    links = json.loads((build(repo) / "metrics.json").read_text(encoding="utf-8"))["requirements"]["links"]
    assert links == {"done": 2, "done_linked": 1, "total": 4, "total_linked": 2}


def test_export_lives_under_requirements(repo: Path) -> None:
    """@relation(BER-020, scope=function)"""
    out = build(repo)
    assert (out / "requirements" / "choice_statistics.html").read_text(encoding="utf-8") == "choice_statistics.html"
    assert (out / "requirements" / "_static" / "base.css").is_file()
    # The start page is the overview, not the export.
    assert "Implementation status" in (out / "index.html").read_text(encoding="utf-8")


def test_report_shows_failures_and_missing_runs(repo: Path) -> None:
    """@relation(BER-022, BER-023, scope=function)"""
    junit = repo / "junit.xml"
    junit.write_text(JUNIT, encoding="utf-8")
    out = build(repo, "--junit", f"Run A={junit}", "--junit", f"Run B={repo / 'missing.xml'}")
    tests = json.loads((out / "metrics.json").read_text(encoding="utf-8"))["tests"]
    assert (tests["total"], tests["passed"], tests["failed"], tests["skipped"]) == (3, 1, 1, 1)
    assert tests["missing"] == ["Run B"]
    report = (out / "tests" / "index.html").read_text(encoding="utf-8")
    assert "1 != 2" in report and "trace &lt;here&gt;" in report
    assert "No report in this run." in report
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "1 failed" in index
    assert 'href="tests/"' in index


def test_truncated_junit_file_counts_as_missing(repo: Path) -> None:
    """@relation(BER-023, scope=function)"""
    junit = repo / "junit.xml"
    junit.write_text(JUNIT[:120], encoding="utf-8")
    out = build(repo, "--junit", f"Run A={junit}")
    tests = json.loads((out / "metrics.json").read_text(encoding="utf-8"))["tests"]
    assert tests["missing"] == ["Run A"]


def test_failed_build_keeps_the_old_site(repo: Path) -> None:
    """@relation(BER-023, scope=function)"""
    out = build(repo)
    (repo / "export" / "index.html").unlink()
    with pytest.raises(SystemExit):
        build(repo)
    assert (out / "index.html").is_file()


def test_tile_without_coverage_has_no_link(repo: Path) -> None:
    """@relation(BER-023, scope=function)"""
    index = (build(repo) / "index.html").read_text(encoding="utf-8")
    assert "No coverage in this run." in index
    assert 'href="coverage/' not in index
    assert "No test report in this run." in index


def test_coverage_tiles_show_share_and_link(repo: Path) -> None:
    """@relation(BER-020, scope=function)"""
    rust_json = repo / "rust.json"
    rust_json.write_text(
        json.dumps({"data": [{"totals": {"lines": {"count": 200, "covered": 150, "percent": 75.0}}}]}),
        encoding="utf-8",
    )
    py_json = repo / "py.json"
    py_json.write_text(
        json.dumps({"totals": {"covered_lines": 1, "num_statements": 8, "percent_covered": 12.5}}),
        encoding="utf-8",
    )
    for name in ("rust-html", "py-html"):
        (repo / name).mkdir()
        (repo / name / "index.html").write_text(name, encoding="utf-8")
    out = build(
        repo,
        "--rust-coverage-json", str(rust_json), "--rust-coverage-html", str(repo / "rust-html"),
        "--python-coverage-json", str(py_json), "--python-coverage-html", str(repo / "py-html"),
    )
    index = (out / "index.html").read_text(encoding="utf-8")
    assert "75.0 %" in index and "12.5 %" in index
    assert 'href="coverage/rust/"' in index and 'href="coverage/python/"' in index
    assert (out / "coverage" / "rust" / "index.html").read_text(encoding="utf-8") == "rust-html"


def test_missing_export_aborts(repo: Path) -> None:
    """@relation(BER-023, scope=function)"""
    (repo / "export" / "index.html").unlink()
    with pytest.raises(SystemExit):
        build(repo)


def test_logo_and_icon_of_the_site(repo: Path) -> None:
    """@relation(BER-020, scope=function)"""
    (repo / "docs").mkdir(exist_ok=True)
    (repo / "docs" / "logo.png").write_bytes(b"logo")
    (repo / "pcm" / "resources").mkdir(parents=True)
    (repo / "pcm" / "resources" / "icon.png").write_bytes(b"icon")
    out = build(repo)
    assert (out / "logo.png").read_bytes() == b"logo"
    assert (out / "favicon.png").read_bytes() == b"icon"
    assert 'src="logo.png"' in (out / "index.html").read_text(encoding="utf-8")
    assert 'href="../favicon.png"' in (out / "tests" / "index.html").read_text(encoding="utf-8")
