# E3 Mod Manager — Curated Mod List

This repository powers the built-in **Mod Browser** in [E3 Mod Manager](https://github.com/Elvenide/E3ModManager) for the Steam game *Main Sequence*.

## How It Works

1. Every mod listed in the E3 Mod Browser is defined as an individual `.yml` file inside the [`mods/`](./mods) directory.
2. When a PR is opened, GitHub Actions automatically validates the YAML schema and verifies that the repository's latest GitHub Release ships either an **`e3.yml`** manifest (preferred) or an **MSCore `manifest.txt`** manifest.
3. On merge to `main` (and every 6 hours on a schedule), GitHub Actions builds [`index.json`](./index.json) with cached release metadata so E3 users can browse mods instantaneously without hitting GitHub API rate limits.
4. The E3 desktop app syncs this repository's `main` branch locally via embedded libgit2 and traverses `mods/` to populate the Mod Browser.

## Adding Your Mod

Want your *Main Sequence* mod featured in the E3 Mod Browser? Read [CONTRIBUTING.md](./CONTRIBUTING.md) and fill out the [Submit a Mod form](https://github.com/Elvenide/E3ModManagerModList/issues/new?template=submit-mod.yml) — no fork required!
