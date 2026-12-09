#!/usr/bin/env python3
"""
Parses a GitHub Issue Form body (`submit-mod.yml`), validates the mod's GitHub Release
(`e3.yml` or MSCore `manifest.txt`), and safely writes `mods/<slug>.yml`.

Outputs JSON metadata to stdout on success, or exits non-zero with a human-readable error on stderr.
"""

import json
import os
import re
import sys
from pathlib import Path

import yaml

# Reuse validation & release-checking logic from build_index.py
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_index  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
MODS_DIR = REPO_ROOT / "mods"


def sanitize_single_line(val: str, max_len: int = 120) -> str:
    # Strip control chars / newlines to prevent GITHUB_OUTPUT or log injection
    cleaned = re.sub(r"[\r\n\t\x00-\x1f\x7f]+", " ", val).strip()
    return cleaned[:max_len]


def parse_issue_form(body: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_key: str | None = None
    lines: list[str] = []

    for line in body.splitlines():
        if line.startswith("### "):
            if current_key is not None:
                sections[current_key] = "\n".join(lines).strip()
            current_key = line[4:].strip().lower()
            lines = []
        else:
            lines.append(line)

    if current_key is not None:
        sections[current_key] = "\n".join(lines).strip()

    def clean(val: str) -> str:
        if val in ("_No response_", "No response", ""):
            return ""
        return val.strip()

    return {k: clean(v) for k, v in sections.items()}


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    slug = slug[:64].strip("-")
    return slug or "mod"


def main() -> int:
    body = os.environ.get("ISSUE_BODY", "")
    if not body.strip():
        print("Issue body is empty.", file=sys.stderr)
        return 1

    fields = parse_issue_form(body)
    name = sanitize_single_line(fields.get("mod name", ""), max_len=100)
    authors_raw = sanitize_single_line(fields.get("author(s)", ""), max_len=200)
    repo_raw = sanitize_single_line(fields.get("github repository", ""), max_len=200)

    if not name or not authors_raw or not repo_raw:
        print(
            "Missing required fields. Please fill out Mod Name, Author(s), and GitHub Repository.",
            file=sys.stderr,
        )
        return 1

    try:
        repo = build_index.normalize_repo(repo_raw)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if ".." in repo:
        print("Invalid repository path.", file=sys.stderr)
        return 1

    authors = [
        sanitize_single_line(a, max_len=64)
        for a in authors_raw.split(",")
        if sanitize_single_line(a, max_len=64)
    ]
    if not authors:
        print("At least one author is required.", file=sys.stderr)
        return 1

    # Check for duplicate repository in mods/
    for existing in list(MODS_DIR.glob("*.yml")) + list(MODS_DIR.glob("*.yaml")):
        try:
            doc = yaml.safe_load(existing.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and doc.get("repo"):
                if build_index.normalize_repo(str(doc["repo"])).lower() == repo.lower():
                    print(
                        f"Repository `{repo}` is already listed in `mods/{existing.name}`.",
                        file=sys.stderr,
                    )
                    return 1
        except Exception:
            continue

    # Verify latest GitHub Release has valid e3.yml or MSCore manifest.txt
    try:
        release_info = build_index.fetch_latest_release_info(repo)
    except Exception as exc:
        print(f"Failed to validate latest release for `{repo}`: {exc}", file=sys.stderr)
        return 1

    if release_info is None:
        print(
            f"No valid latest GitHub Release with `e3.yml` or MSCore `manifest.txt` was found for `{repo}`.",
            file=sys.stderr,
        )
        return 1

    slug = slugify(name)
    target = (MODS_DIR / f"{slug}.yml").resolve()
    if target.parent != MODS_DIR.resolve():
        print("Blocked invalid target filename.", file=sys.stderr)
        return 1
    if target.exists():
        slug = slugify(repo.replace("/", "-"))
        target = (MODS_DIR / f"{slug}.yml").resolve()
        if target.parent != MODS_DIR.resolve():
            print("Blocked invalid target filename.", file=sys.stderr)
            return 1

    # Serialize via yaml.safe_dump so untrusted strings can never inject YAML keys
    payload = {
        "name": name,
        "authors": authors,
        "repo": repo,
    }
    target.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    result = {
        "file": f"mods/{target.name}",
        "slug": slug,
        "name": name,
        "authors": authors,
        "repo": repo,
        "format": sanitize_single_line(str(release_info["format"]), max_len=24),
        "version": sanitize_single_line(str(release_info["version"]), max_len=48),
    }
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
