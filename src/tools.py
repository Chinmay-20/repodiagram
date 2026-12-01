"""Read-only tools the model uses to explore a repository.

Every path is resolved inside the repository root. Paths with "..", absolute paths and
symlinks that lead outside the root are refused.
"""

from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path, PurePosixPath

IGNORED_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", "build", "dist", "target", "out", "coverage",
    ".venv", "venv", "__pycache__", ".idea", ".vscode", ".gradle", ".mypy_cache",
    ".pytest_cache", ".tox",
})
MAX_FILE_BYTES = 2_000_000
MAX_OUTPUT_CHARS = 12_000
MAX_READ_LINES = 300
MAX_LIST_ENTRIES = 400
MAX_GREP_MATCHES = 100
MAX_GREP_LINE_CHARS = 1_000

TOOL_SPECS = [
    {"toolSpec": {
        "name": "list_dir",
        "description": "List folders and files under a repository folder as an indented tree. "
                       "Build output and dependency folders are skipped.",
        "inputSchema": {"json": {"type": "object", "properties": {
            "path": {"type": "string", "description": "Folder relative to the repository root. Default: the root."},
            "depth": {"type": "integer", "description": "Folder levels to show, 1 to 4. Default 2."},
        }}},
    }},
    {"toolSpec": {
        "name": "read_file",
        "description": "Read a text file with line numbers. Returns at most 300 lines per call.",
        "inputSchema": {"json": {"type": "object", "properties": {
            "path": {"type": "string", "description": "File relative to the repository root."},
            "start_line": {"type": "integer", "description": "First line, 1-based. Default 1."},
            "end_line": {"type": "integer", "description": "Last line, inclusive. Default: end of file."},
        }, "required": ["path"]}},
    }},
    {"toolSpec": {
        "name": "grep",
        "description": "Search file contents with a Python regular expression. "
                       "Returns up to 100 matches as path:line: text.",
        "inputSchema": {"json": {"type": "object", "properties": {
            "pattern": {"type": "string", "description": "Python regular expression, e.g. 'def send\\b' or 'class \\w+Handler'."},
            "path": {"type": "string", "description": "Folder or file to search, relative to the root. Default: the root."},
            "glob": {"type": "string", "description": "Only search files whose name or path matches, e.g. '*.py'."},
        }, "required": ["pattern"]}},
    }},
]


class ToolError(Exception):
    """A bad tool call the model can correct. The message is sent back to the model."""


class RepoTools:
    """list_dir, read_file and grep over one repository."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise ValueError(f"not a directory: {root}")
        self._cache: dict[Path, list[str]] = {}

    def call(self, name: str, args: object) -> str:
        """Run one tool call from the model and return its text output."""
        if not isinstance(args, dict):
            raise ToolError("tool input must be a JSON object")
        if name == "list_dir":
            text = self.list_dir(args.get("path", "."), _int(args, "depth", 2, 1, 4))
        elif name == "read_file":
            text = self.read_file(args.get("path"), _int(args, "start_line", 1, 1, 10**9),
                                  _int(args, "end_line", None, 1, 10**9))
        elif name == "grep":
            text = self.grep(args.get("pattern"), args.get("path", "."), args.get("glob"))
        else:
            raise ToolError(f"unknown tool: {name}")
        if len(text) > MAX_OUTPUT_CHARS:
            text = text[:MAX_OUTPUT_CHARS] + "\n[output truncated; ask for less]"
        return text

    def resolve(self, path: object) -> Path:
        """Absolute path for a repo-relative path. Refuses anything that leads outside the root."""
        if not isinstance(path, str):
            raise ToolError("path must be a string")
        cleaned = path.strip().replace("\\", "/")
        pure = PurePosixPath(cleaned or ".")
        if pure.is_absolute() or cleaned.startswith("~") or ".." in pure.parts:
            raise ToolError(f"use a path relative to the repository root, without '..': {path}")
        full = (self.root / pure).resolve()
        if not full.is_relative_to(self.root):
            raise ToolError(f"path leads outside the repository: {path}")
        return full

    def relative(self, full: Path) -> str:
        """Repo-relative POSIX path for an absolute path inside the root."""
        return full.relative_to(self.root).as_posix()

    def lines(self, path: str) -> list[str]:
        """Lines of a text file, cached. Raises ToolError for missing, binary or very large files."""
        full = self.resolve(path)
        if full not in self._cache:
            self._cache[full] = _read_text_lines(full, path)
        return self._cache[full]

    def list_dir(self, path: str = ".", depth: int = 2) -> str:
        """Indented tree, folders first, skipping build and dependency folders."""
        start = self.resolve(path)
        if not start.is_dir():
            raise ToolError(f"not a folder: {path}")
        rows: list[str] = []

        def walk(folder: Path, level: int) -> None:
            try:
                with os.scandir(folder) as found:
                    entries = sorted(found, key=lambda e: (not e.is_dir(follow_symlinks=False), e.name))
            except OSError as err:
                rows.append("  " * level + f"[cannot list: {err.strerror}]")
                return
            for entry in entries:
                if len(rows) >= MAX_LIST_ENTRIES:
                    return
                is_dir = entry.is_dir(follow_symlinks=False)
                if is_dir and entry.name in IGNORED_DIRS:
                    continue
                rows.append("  " * level + entry.name + ("/" if is_dir else ""))
                if is_dir and level + 1 < depth:
                    walk(Path(entry.path), level + 1)

        walk(start, 0)
        if len(rows) >= MAX_LIST_ENTRIES:
            rows.append(f"[stopped at {MAX_LIST_ENTRIES} entries; list a subfolder instead]")
        return "\n".join([f"{self.relative(start)}/", *(rows or ["(empty)"])])

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        """Numbered lines start_line..end_line (1-based, inclusive), at most MAX_READ_LINES per call."""
        lines = self.lines(path)
        shown = self.relative(self.resolve(path))
        if not lines:
            return f"{shown} is empty"
        if start_line > len(lines):
            raise ToolError(f"{shown} has only {len(lines)} lines")
        end = len(lines) if end_line is None else min(end_line, len(lines))
        if end < start_line:
            raise ToolError("end_line must not be before start_line")
        note = ""
        if end - start_line + 1 > MAX_READ_LINES:
            end = start_line + MAX_READ_LINES - 1
            note = f"\n[showing {MAX_READ_LINES} lines; continue with start_line={end + 1}]"
        width = len(str(end))
        body = "\n".join(f"{n:>{width}}| {lines[n - 1]}" for n in range(start_line, end + 1))
        return f"{shown} (lines {start_line}-{end} of {len(lines)})\n{body}{note}"

    def grep(self, pattern: str, path: str = ".", glob: str | None = None) -> str:
        """Lines matching a Python regular expression, as path:line: text."""
        if not isinstance(pattern, str) or not pattern:
            raise ToolError("pattern must be a non-empty string")
        if glob is not None and not isinstance(glob, str):
            raise ToolError("glob must be a string")
        try:
            regex = re.compile(pattern)
        except re.error as err:
            raise ToolError(f"invalid regular expression: {err}") from None
        matches: list[str] = []
        for full in self._files(self.resolve(path)):
            shown = self.relative(full)
            if glob and not (fnmatch.fnmatch(full.name, glob) or fnmatch.fnmatch(shown, glob)):
                continue
            try:
                lines = _read_text_lines(full, shown)
            except ToolError:
                continue
            for number, text in enumerate(lines, 1):
                if len(text) <= MAX_GREP_LINE_CHARS and regex.search(text):
                    matches.append(f"{shown}:{number}: {text.strip()[:200]}")
                    if len(matches) >= MAX_GREP_MATCHES:
                        matches.append(f"[stopped at {MAX_GREP_MATCHES} matches; narrow the pattern, path or glob]")
                        return "\n".join(matches)
        return "\n".join(matches) if matches else "no matches"

    def _files(self, start: Path):
        """Files under start in a stable order, skipping ignored folders and symlinks that leave the root."""
        if start.is_file():
            yield start
            return
        for folder, subfolders, names in os.walk(start):
            subfolders[:] = sorted(d for d in subfolders if d not in IGNORED_DIRS)
            for name in sorted(names):
                full = Path(folder) / name
                if full.is_symlink() and not full.resolve().is_relative_to(self.root):
                    continue
                yield full


def _read_text_lines(full: Path, shown: str) -> list[str]:
    if not full.is_file():
        raise ToolError(f"no such file: {shown}")
    try:
        if full.stat().st_size > MAX_FILE_BYTES:
            raise ToolError(f"file is too large to read: {shown}")
        data = full.read_bytes()
    except OSError as err:
        raise ToolError(f"cannot read {shown}: {err.strerror}") from None
    if b"\0" in data[:8192]:
        raise ToolError(f"not a text file: {shown}")
    # Split on "\n" only, as editors and GitHub do. str.splitlines() also breaks on form feeds,
    # Unicode line separators and other characters, which would shift every later line number.
    lines = data.decode("utf-8", errors="replace").split("\n")
    if lines[-1] == "":
        lines.pop()  # a final newline ends the last line; it does not start a new one
    return [line[:-1] if line.endswith("\r") else line for line in lines]


def _int(args: dict, key: str, default: int | None, low: int, high: int) -> int | None:
    value = args.get(key)
    if value is None:
        return default
    if isinstance(value, bool):
        raise ToolError(f"{key} must be an integer")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ToolError(f"{key} must be an integer") from None
    return max(low, min(high, number))
