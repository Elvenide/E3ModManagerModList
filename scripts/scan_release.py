#!/usr/bin/env python3
"""
Free, local release archive scanner for E3ModManagerModList CI:
- Zip-slip & zip-bomb bounds (2,000 entries, 500 MB uncompressed, 250 MB download)
- Blocked executable/script extensions (.exe, .bat, .ps1, .vbs, .msi, .scr, .sh, etc.)
  NOTE: .dll files are legitimate in UE4SS mods and are NEVER flagged for existing.
- ClamAV malware scan (`clamscan`) when available on the runner
- Static Lua heuristics (advisory warnings for reviewer visibility)
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

MAX_DOWNLOAD_BYTES = 250 * 1024 * 1024
MAX_ZIP_ENTRIES = 2_000
MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024

BLOCKED_EXTENSIONS = {
    ".exe",
    ".bat",
    ".cmd",
    ".ps1",
    ".psm1",
    ".vbs",
    ".vbe",
    ".js",
    ".jse",
    ".wsf",
    ".wsh",
    ".msi",
    ".msp",
    ".scr",
    ".com",
    ".pif",
    ".cpl",
    ".hta",
    ".jar",
    ".lnk",
    ".reg",
    ".sh",
}

LUA_WARNING_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("os.execute invocation", re.compile(r"\bos\.execute\s*\(", re.IGNORECASE)),
    ("io.popen invocation", re.compile(r"\bio\.popen\s*\(", re.IGNORECASE)),
    ("PowerShell command reference", re.compile(r"\bpowershell(?:\.exe)?\b", re.IGNORECASE)),
    ("Discord webhook URL", re.compile(r"https?://(?:canary\.|ptb\.)?discord(?:app)?\.com/api/webhooks/", re.IGNORECASE)),
]


def _download_bytes(url: str, token: str | None = None) -> bytes:
    headers = {"User-Agent": "E3ModManagerModList-Scanner/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        cl = resp.headers.get("Content-Length")
        if cl and int(cl) > MAX_DOWNLOAD_BYTES:
            raise ValueError(f"Release zip exceeds 250 MB limit ({cl} bytes)")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("Release zip exceeds 250 MB limit")
            chunks.append(chunk)
        return b"".join(chunks)


def scan_zip_bytes(zip_bytes: bytes) -> dict:
    blocked_files: list[str] = []
    warnings: list[str] = []
    clamav_hits: list[str] = []

    with tempfile.TemporaryDirectory(prefix="e3-scan-") as tmp:
        tmp_path = Path(tmp)
        total_uncompressed = 0

        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                return {
                    "blocked": True,
                    "blocked_files": [f"Archive has too many entries ({len(infos)} > {MAX_ZIP_ENTRIES})"],
                    "clamav_hits": [],
                    "warnings": [],
                }

            for info in infos:
                norm = info.filename.replace("\\", "/")
                if ".." in norm.split("/") or norm.startswith("/") or ":" in norm:
                    blocked_files.append(f"Unsafe path traversal entry: {norm}")
                    continue
                if info.is_dir():
                    continue

                ext = Path(norm).suffix.lower()
                if ext in BLOCKED_EXTENSIONS:
                    blocked_files.append(norm)

                remaining = MAX_UNCOMPRESSED_BYTES - total_uncompressed
                with zf.open(info, "r") as src:
                    data = src.read(remaining + 1)
                total_uncompressed += len(data)
                if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                    return {
                        "blocked": True,
                        "blocked_files": ["Archive exceeds 500 MB uncompressed limit (possible zip bomb)"],
                        "clamav_hits": [],
                        "warnings": [],
                    }

                out_file = tmp_path / norm
                out_file.parent.mkdir(parents=True, exist_ok=True)
                out_file.write_bytes(data)

                if ext == ".lua":
                    text = data.decode("utf-8", errors="ignore")
                    for label, pattern in LUA_WARNING_PATTERNS:
                        if pattern.search(text):
                            warnings.append(f"{norm}: {label}")

        # Run ClamAV if available on the runner
        if shutil.which("clamscan"):
            proc = subprocess.run(
                ["clamscan", "--no-summary", "--infected", "-r", str(tmp_path)],
                capture_output=True,
                text=True,
                timeout=180,
            )
            # clamscan exit code 1 == virus(es) found
            if proc.returncode == 1:
                for line in proc.stdout.splitlines():
                    line = line.strip()
                    if line:
                        rel_line = line.replace(str(tmp_path), "").lstrip("/\\")
                        clamav_hits.append(rel_line)

    return {
        "blocked": bool(blocked_files or clamav_hits),
        "blocked_files": blocked_files,
        "clamav_hits": clamav_hits,
        "warnings": warnings,
    }


def scan_zip_url(url: str) -> dict:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    data = _download_bytes(url, token=token)
    return scan_zip_bytes(data)
