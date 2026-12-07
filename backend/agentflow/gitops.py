from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Git command failed")
    return result.stdout.strip()


def validate_repo(value: str, architecture: str):
    repo = Path(value).expanduser().resolve()
    if not repo.is_dir():
        raise ValueError("Target repository directory does not exist on this machine")
    root = Path(git(repo, "rev-parse", "--show-toplevel")).resolve()
    if root != repo:
        raise ValueError("Select the root of the target Git repository")
    if git(repo, "status", "--porcelain"):
        raise ValueError("Target checkout must be clean before starting a run")
    sha = git(repo, "rev-parse", "HEAD")
    document = (repo / architecture).resolve()
    if not document.is_relative_to(repo) or not document.is_file():
        raise ValueError("Select an existing architecture.md file inside the target repository")
    return repo, sha, document.relative_to(repo).as_posix()


def changed_files(repo: Path):
    tracked = git(repo, "diff", "--name-only", "HEAD", "-z")
    other = git(repo, "ls-files", "--others", "--exclude-standard", "-z")
    return sorted({x for x in (tracked + "\x00" + other).split("\x00") if x})


def ensure_scope(repo: Path, allowed: list[str]):
    changed = changed_files(repo)
    outside = set(changed) - set(allowed)
    if outside:
        raise ValueError("Changes outside the approved subtask: " + ", ".join(sorted(outside)))
    for name in changed:
        if not (repo / name).resolve().is_relative_to(repo.resolve()):
            raise ValueError(f"Changed file escapes the checkout through a symlink: {name}")
    return changed


def file_digests(repo: Path, files: list[str]):
    return {
        name: hashlib.sha256((repo / name).read_bytes()).hexdigest() if (repo / name).is_file() else "missing"
        for name in files
    }


def context(repo: Path, architecture: str):
    return {
        "head": git(repo, "rev-parse", "HEAD"),
        "files": git(repo, "ls-files").splitlines()[:1500],
        "architecture_path": architecture,
        "architecture_document": (repo / architecture).read_text(errors="replace")[:50000],
    }
