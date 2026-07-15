"""Conservative, in-memory application of model-proposed unified diffs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Mapping


class PatchError(ValueError):
    """Raised when a suggested patch is unsafe, ambiguous, or inapplicable."""


@dataclass(frozen=True)
class FilePatch:
    path: str
    hunks: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...]


def _safe_path(header_value: str) -> str:
    raw = header_value.split("\t", 1)[0].strip()
    if raw in ("/dev/null", "NUL"):
        raise PatchError("creating or deleting files is not supported")
    if raw.startswith(("a/", "b/")):
        raw = raw[2:]
    path = PurePosixPath(raw.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise PatchError(f"unsafe patch path: {header_value!r}")
    return path.as_posix()


def _parse_unified_diff(diff: str) -> list[FilePatch]:
    lines = diff.splitlines()
    patches: list[FilePatch] = []
    index = 0

    def starts_file_patch(position: int) -> bool:
        return (
            position + 1 < len(lines)
            and lines[position].startswith("--- ")
            and lines[position + 1].startswith("+++ ")
        )

    while index < len(lines):
        if not starts_file_patch(index):
            index += 1
            continue

        old_path = _safe_path(lines[index][4:])
        index += 1
        if index >= len(lines) or not lines[index].startswith("+++ "):
            raise PatchError("each --- header must be followed by a +++ header")
        new_path = _safe_path(lines[index][4:])
        if old_path != new_path:
            raise PatchError("renaming files is not supported")
        index += 1

        hunks: list[tuple[tuple[str, ...], tuple[str, ...]]] = []
        while index < len(lines) and not starts_file_patch(index):
            if not lines[index].startswith("@@"):
                index += 1
                continue
            index += 1
            old_lines: list[str] = []
            new_lines: list[str] = []
            while (
                index < len(lines)
                and not lines[index].startswith("@@")
                and not starts_file_patch(index)
            ):
                line = lines[index]
                if line.startswith("\\ No newline at end of file"):
                    index += 1
                    continue
                if not line or line[0] not in (" ", "+", "-"):
                    raise PatchError(f"invalid unified-diff line: {line!r}")
                if line[0] in (" ", "-"):
                    old_lines.append(line[1:])
                if line[0] in (" ", "+"):
                    new_lines.append(line[1:])
                index += 1

            if not old_lines:
                raise PatchError("pure insertions require context and are not supported")
            hunks.append((tuple(old_lines), tuple(new_lines)))

        if not hunks:
            raise PatchError(f"patch for {new_path} contains no hunks")
        patches.append(FilePatch(new_path, tuple(hunks)))

    if not patches:
        raise PatchError("suggested fix does not contain a unified diff")
    return patches


def apply_unified_diff(config: Mapping[str, str], diff: str) -> dict[str, str]:
    """Apply a diff to a copied config mapping without touching the filesystem.

    Each old hunk must occur exactly once. This intentionally rejects fuzzy patches,
    new files, deletions, renames, and path traversal rather than guessing.
    """

    patched = dict(config)
    for file_patch in _parse_unified_diff(diff):
        if file_patch.path not in patched:
            raise PatchError(f"patch targets unknown config file: {file_patch.path}")

        original = patched[file_patch.path]
        had_trailing_newline = original.endswith("\n")
        source_lines = original.splitlines()

        for old_lines, new_lines in file_patch.hunks:
            width = len(old_lines)
            matches = [
                position
                for position in range(len(source_lines) - width + 1)
                if tuple(source_lines[position : position + width]) == old_lines
            ]
            if not matches:
                raise PatchError(
                    f"patch hunk does not match current content in {file_patch.path}"
                )
            if len(matches) > 1:
                raise PatchError(
                    f"patch hunk is ambiguous in {file_patch.path}; add more context"
                )
            position = matches[0]
            source_lines[position : position + width] = new_lines

        value = "\n".join(source_lines)
        if had_trailing_newline:
            value += "\n"
        patched[file_patch.path] = value

    return patched
