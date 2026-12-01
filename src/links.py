"""Links from a verified file and line to a code browser."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from urllib.parse import quote

_GITHUB_REMOTE = re.compile(
    r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"(?P<owner>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


def github_template(remote: str, commit: str) -> str | None:
    """GitHub blob-URL template pinned to a commit, or None when the remote is not GitHub."""
    match = _GITHUB_REMOTE.match(remote.strip())
    if not match or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return None
    return f"https://github.com/{match['owner']}/{match['repo']}/blob/{commit}/{{path}}#L{{line}}"


class LinkBuilder:
    """Fills {path}, {line} and {commit} in a URL template. Without a template it returns None."""

    def __init__(self, template: str | None, prefix: str = "", commit: str = ""):
        self.template = template
        self.prefix = prefix  # where the repo root sits inside its git checkout, e.g. "sub/dir/"
        self.commit = commit

    @classmethod
    def for_repo(cls, root: Path, template: str | None = None) -> LinkBuilder:
        """Use the given template, or a GitHub one when the repo's origin remote is on GitHub."""
        commit = _git(root, "rev-parse", "HEAD") or ""
        prefix = _git(root, "rev-parse", "--show-prefix") or ""
        if template is None:
            remote = _git(root, "remote", "get-url", "origin")
            template = github_template(remote, commit) if remote else None
        return cls(template, prefix, commit)

    def __call__(self, path: str, line: int) -> str | None:
        if not self.template:
            return None
        return (self.template.replace("{path}", quote(self.prefix + path))
                .replace("{line}", str(line))
                .replace("{commit}", self.commit))


def _git(root: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                              timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None
