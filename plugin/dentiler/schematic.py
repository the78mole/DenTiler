"""Sheet paths of footprints from the schematic files.

KiCad 10 does not deliver the sheet name of a footprint through the IPC API
(``symbol_sheet_name`` stays empty). The footprint knows the UUID path of its
symbol, though. This module reads the hierarchy of the schematic files and
turns such a path into the readable sheet path, e.g. ``/Power/Charger/``.

@relation(PLA-020, PLA-034, scope=file)
"""

from __future__ import annotations

import re
from pathlib import Path

_TOKEN = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def parse_sexpr(text: str) -> list:
    """Parses a KiCad file in S-expression format into nested lists of strings."""
    stack: list[list] = [[]]
    position = 0
    length = len(text)
    while position < length:
        match = _TOKEN.match(text, position)
        if not match:
            # Only whitespace is left.
            break
        position = match.end()
        opening, closing, quoted, atom = match.groups()
        if opening:
            stack.append([])
        elif closing:
            if len(stack) == 1:
                raise ValueError("unbalanced parenthesis")
            done = stack.pop()
            stack[-1].append(done)
        elif quoted is not None:
            stack[-1].append(re.sub(r"\\(.)", r"\1", quoted))
        elif atom is not None:
            stack[-1].append(atom)
    if len(stack) != 1:
        raise ValueError("unbalanced parenthesis")
    return stack[0][0] if stack[0] else []


def _children(node: list, name: str) -> list[list]:
    return [child for child in node[1:] if isinstance(child, list) and child and child[0] == name]


def _value(node: list, name: str) -> str | None:
    for child in _children(node, name):
        if len(child) > 1 and isinstance(child[1], str):
            return child[1]
    return None


def _property(node: list, name: str) -> str | None:
    for child in _children(node, "property"):
        if len(child) > 2 and child[1] == name:
            return child[2]
    return None


def sheet_paths(root: Path) -> dict[tuple[str, ...], str]:
    """Maps the UUID path of every sheet to its readable path.

    The root sheet has the empty UUID path and the path ``/``. Files that
    cannot be read are left out with their sub-sheets.
    """
    result: dict[tuple[str, ...], str] = {(): "/"}

    def walk(file: Path, uuids: tuple[str, ...], names: str, seen: frozenset[Path]) -> None:
        try:
            tree = parse_sexpr(file.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            return
        for sheet in _children(tree, "sheet"):
            uuid = _value(sheet, "uuid")
            name = _property(sheet, "Sheetname") or _property(sheet, "Sheet name")
            filename = _property(sheet, "Sheetfile") or _property(sheet, "Sheet file")
            if not uuid or not name:
                continue
            path = uuids + (uuid,)
            readable = f"{names}{name}/"
            result[path] = readable
            if filename:
                child = (file.parent / filename).resolve()
                if child not in seen:
                    walk(child, path, readable, seen | {child})

    root = Path(root)
    walk(root, (), "/", frozenset({root.resolve()}))
    return result


def root_uuid(root: Path) -> str | None:
    """UUID of the root sheet, which some paths start with."""
    try:
        return _value(parse_sexpr(Path(root).read_text(encoding="utf-8")), "uuid")
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def sheet_of(symbol_path: list[str], paths: dict[tuple[str, ...], str], root: str | None = None) -> str | None:
    """Readable sheet path of a symbol given by its UUID path.

    The last UUID belongs to the symbol itself, the ones before to the sheets.
    """
    sheets = tuple(symbol_path[:-1])
    if root and sheets and sheets[0] == root:
        sheets = sheets[1:]
    return paths.get(sheets)
