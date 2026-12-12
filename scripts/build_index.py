#!/usr/bin/env python3
"""
Validates mods/*.yml entries and builds index.json for E3ModManagerModList.
Usage:
  python scripts/build_index.py --validate-only   # PR CI check
  python scripts/build_index.py                   # Build and write index.json
"""

import argparse
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:
    import yaml
except ImportError:
    print("ERROR: PyYAML is required (pip install pyyaml)", file=sys.stderr)
    sys.exit(1)

REPO_ROOT = Path(__file__).resolve().parent.parent
MODS_DIR = REPO_ROOT / "mods"
INDEX_PATH = REPO_ROOT / "index.json"
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")

REPO_RE = re.compile(
    r"^(?:https?://(?:www\.)?github\.com/)?([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)


def normalize_repo(raw: str) -> str:
    match = REPO_RE.match(raw.strip())
    if not match:
        raise ValueError(f"Invalid GitHub repo format: {raw!r}")
    return match.group(1)


def github_get(url: str, accept: str = "application/vnd.github+json") -> bytes:
    headers = {
        "User-Agent": "E3ModManagerModList-Indexer/1.0",
        "Accept": accept,
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def parse_mscore_manifest(text: str) -> dict:
    data = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            data[k.strip().lower()] = v.strip()
    required = ["name", "version", "zip", "sha256", "size"]
    missing = [k for k in required if not data.get(k)]
    if missing:
        raise ValueError(f"manifest.txt missing required keys: {missing}")
    deps = []
    if data.get("min_mscore_native"):
        deps.append({"repo": "xxalex3xx97/MSCore", "version": f">= {data['min_mscore_native']}"})
    return {
        "format": "mscore",
        "name": data["name"],
        "version": data["version"],
        "game_versions": [],
        "zip": data["zip"],
        "sha256": data["sha256"],
        "size": int(data["size"]),
        "description": None,
        "icon": None,
        "dependencies": deps,
    }


VALID_CATEGORIES = {
    c.lower(): c
    for c in [
        "Aesthetics",
        "Cheats",
        "Equipment",
        "Game Mechanics",
        "Library",
        "Machines",
        "Management",
        "Multiplayer",
        "Optimization",
        "Progression",
        "Ship Modules",
        "Station Modules",
        "Utility",
    ]
}


def normalize_categories(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        key = str(item or "").strip().lower()
        canonical = VALID_CATEGORIES.get(key)
        if canonical and canonical not in out:
            out.append(canonical)
            if len(out) >= 4:
                break
    return out


def normalize_images(raw) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        val = str(item or "").strip()
        if val and val not in out:
            out.append(val)
            if len(out) >= 4:
                break
    return out


def normalize_url(raw) -> str | None:
    if not raw:
        return None
    val = str(raw).strip()
    return val if val.startswith(("https://", "http://")) else None


def parse_e3_yml(text: str) -> dict:
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict):
        raise ValueError("e3.yml must be a YAML mapping")
    required = ["name", "version", "game-versions", "zip", "sha-256", "size"]
    missing = [k for k in required if doc.get(k) is None]
    if missing:
        raise ValueError(f"e3.yml missing required fields: {missing}")
    if not isinstance(doc["game-versions"], list):
        raise ValueError("e3.yml game-versions must be a list")
    deps = []
    for dep in doc.get("dependencies") or []:
        if not isinstance(dep, dict) or not dep.get("repo") or not dep.get("version"):
            raise ValueError("Each dependency in e3.yml must have 'repo' and 'version'")
        deps.append({"repo": normalize_repo(str(dep["repo"])), "version": str(dep["version"])})
    raw_images = doc.get("images") or doc.get("example-images") or doc.get("example_images")
    raw_donate = doc.get("donate") or doc.get("donation") or doc.get("donation-link") or doc.get("donation_link")
    raw_website = doc.get("website") or doc.get("homepage") or doc.get("url")
    return {
        "format": "e3",
        "name": str(doc["name"]),
        "version": str(doc["version"]),
        "game_versions": [str(v) for v in doc["game-versions"]],
        "zip": str(doc["zip"]),
        "sha256": str(doc["sha-256"]),
        "size": int(doc["size"]),
        "description": doc.get("description"),
        "icon": doc.get("icon"),
        "dependencies": deps,
        "categories": normalize_categories(doc.get("categories")),
        "images": normalize_images(raw_images),
        "donate": normalize_url(raw_donate),
        "website": normalize_url(raw_website),
    }


def fetch_total_downloads(repo: str) -> int:
    """Sums download_count across all .zip assets in up to 100 releases (1 authenticated API call)."""
    url = f"https://api.github.com/repos/{repo}/releases?per_page=100"
    try:
        releases = json.loads(github_get(url).decode("utf-8"))
    except Exception:
        return 0
    if not isinstance(releases, list):
        return 0
    total = 0
    for rel in releases:
        for asset in rel.get("assets") or []:
            name = str(asset.get("name") or "").lower()
            if name.endswith(".zip"):
                total += int(asset.get("download_count") or 0)
    return total


def fetch_latest_release_info(repo: str) -> dict | None:
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        release = json.loads(github_get(url).decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise

    assets = {a["name"]: a for a in release.get("assets", [])}
    parsed = None
    if "e3.yml" in assets:
        raw = github_get(assets["e3.yml"]["browser_download_url"], accept="application/octet-stream").decode("utf-8")
        parsed = parse_e3_yml(raw)
    elif "manifest.txt" in assets:
        raw = github_get(assets["manifest.txt"]["browser_download_url"], accept="application/octet-stream").decode("utf-8")
        parsed = parse_mscore_manifest(raw)
    else:
        return None

    zip_name = parsed["zip"]
    if zip_name not in assets:
        raise ValueError(f"Release manifest references zip {zip_name!r}, which is not in release assets")

    parsed["tag"] = release.get("tag_name")
    parsed["published_at"] = release.get("published_at")
    parsed["download_url"] = assets[zip_name]["browser_download_url"]
    if parsed.get("icon") and not str(parsed["icon"]).startswith(("http://", "https://")):
        icon_name = str(parsed["icon"])
        if icon_name in assets:
            parsed["icon"] = assets[icon_name]["browser_download_url"]
    resolved_images = []
    for img in parsed.get("images") or []:
        if str(img).startswith(("http://", "https://")):
            resolved_images.append(str(img))
        elif str(img) in assets:
            resolved_images.append(assets[str(img)]["browser_download_url"])
    parsed["images"] = resolved_images
    repo_meta = {}
    try:
        repo_meta = json.loads(github_get(f"https://api.github.com/repos/{repo}").decode("utf-8"))
    except Exception:
        pass

    license_info = repo_meta.get("license") if isinstance(repo_meta, dict) else None
    license_name = None
    if isinstance(license_info, dict):
        spdx = str(license_info.get("spdx_id") or "").strip()
        name = str(license_info.get("name") or "").strip()
        if spdx and spdx.upper() != "NOASSERTION":
            license_name = spdx
        elif name and name.lower() != "other":
            license_name = name
    parsed["license"] = license_name

    if not parsed.get("description") and isinstance(repo_meta, dict):
        parsed["description"] = repo_meta.get("description") or None
    if not parsed.get("description"):
        body = (release.get("body") or "").strip().splitlines()
        parsed["description"] = body[0][:220] if body else None
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--strict-releases", action="store_true")
    parser.add_argument("--scan-all", action="store_true", help="Run ClamAV + safety scan on every mod release")
    parser.add_argument("--scan-new-releases", action="store_true", help="Scan releases whose sha256 changed since previous index.json")
    parser.add_argument("--quarantine-report", type=str, default=None, help="Write JSON list of quarantined releases")
    args = parser.parse_args()

    previous_by_repo: dict[str, dict] = {}
    if INDEX_FILE.is_file():
        try:
            prev_doc = json.loads(INDEX_FILE.read_text(encoding="utf-8"))
            for prev_mod in prev_doc.get("mods") or []:
                if isinstance(prev_mod, dict) and prev_mod.get("repo"):
                    previous_by_repo[str(prev_mod["repo"]).lower()] = prev_mod
        except Exception:
            pass

    if args.scan_all or args.scan_new_releases:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from scan_release import scan_zip_url
    else:
        scan_zip_url = None

    seen_repos = set()
    entries = []
    errors = []
    quarantined = []

    for yml_file in sorted(MODS_DIR.glob("*.yml")) + sorted(MODS_DIR.glob("*.yaml")):
        try:
            doc = yaml.safe_load(yml_file.read_text(encoding="utf-8"))
            if not isinstance(doc, dict):
                raise ValueError("File must contain a YAML mapping")
            name = doc.get("name")
            authors_raw = doc.get("authors")
            repo_raw = doc.get("repo")
            if not name or not authors_raw or not repo_raw:
                raise ValueError("Required keys: name, authors, repo")
            authors = [str(authors_raw)] if isinstance(authors_raw, str) else [str(a) for a in authors_raw]
            repo = normalize_repo(str(repo_raw))
            if repo.lower() in seen_repos:
                raise ValueError(f"Duplicate repo entry: {repo}")
            seen_repos.add(repo.lower())

            release_info = fetch_latest_release_info(repo)
            if release_info is None and args.strict_releases:
                raise ValueError(f"No valid E3 (e3.yml) or MSCore (manifest.txt) latest release found for {repo}")

            prev_entry = previous_by_repo.get(repo.lower())
            prev_sha = prev_entry.get("sha256") if prev_entry else None
            new_sha = release_info.get("sha256") if release_info else None

            should_scan = bool(
                scan_zip_url
                and release_info
                and release_info.get("download_url")
                and (args.scan_all or (args.scan_new_releases and new_sha != prev_sha))
            )
            if should_scan:
                scan_result = scan_zip_url(release_info["download_url"])
                for w in scan_result.get("warnings") or []:
                    print(f"[WARN] {yml_file.name} ({repo}): {w}")
                if scan_result.get("blocked"):
                    reasons = (scan_result.get("clamav_hits") or []) + (scan_result.get("blocked_files") or [])
                    reason_str = "; ".join(reasons)
                    if args.validate_only:
                        raise ValueError(f"Security scan failed: {reason_str}")
                    print(f"[QUARANTINE] {yml_file.name} ({repo} v{release_info.get('version')}): {reason_str}", file=sys.stderr)
                    quarantined.append({
                        "file": yml_file.name,
                        "name": str(name),
                        "repo": repo,
                        "version": release_info.get("version"),
                        "sha256": new_sha,
                        "clamav_hits": scan_result.get("clamav_hits") or [],
                        "blocked_files": scan_result.get("blocked_files") or [],
                        "warnings": scan_result.get("warnings") or [],
                    })
                    if prev_entry:
                        entries.append(prev_entry)
                    continue

            total_downloads = 0 if args.validate_only else fetch_total_downloads(repo)

            entry = {
                "file": yml_file.name,
                "name": str(name),
                "authors": authors,
                "repo": repo,
                "format": release_info["format"] if release_info else None,
                "latest_version": release_info["version"] if release_info else None,
                "sha256": new_sha,
                "game_versions": release_info["game_versions"] if release_info else [],
                "description": release_info["description"] if release_info else None,
                "icon": release_info.get("icon") if release_info else None,
                "dependencies": release_info["dependencies"] if release_info else [],
                "published_at": release_info["published_at"] if release_info else None,
                "size": release_info["size"] if release_info else None,
                "downloads": total_downloads,
                "categories": release_info.get("categories", []) if release_info else [],
                "images": release_info.get("images", []) if release_info else [],
                "donate": release_info.get("donate") if release_info else None,
                "website": release_info.get("website") if release_info else None,
                "license": release_info.get("license") if release_info else None,
            }
            entries.append(entry)
            status = f"{entry['format']} v{entry['latest_version']}" if release_info else "no release yet"
            print(f"[OK] {yml_file.name}: {repo} ({status})")
        except Exception as exc:
            errors.append(f"{yml_file.name}: {exc}")
            print(f"[ERR] {yml_file.name}: {exc}", file=sys.stderr)

    if args.quarantine_report:
        Path(args.quarantine_report).write_text(
            json.dumps(quarantined, indent=2) + "\n", encoding="utf-8"
        )

    if errors:
        print(f"\nValidation failed with {len(errors)} error(s).", file=sys.stderr)
        return 1

    if not args.validate_only:
        payload = {
            "schema_version": 1,
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "mods": entries,
        }
        INDEX_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\nWrote {INDEX_PATH} with {len(entries)} mods.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
