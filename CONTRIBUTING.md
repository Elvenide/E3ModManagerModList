# Contributing a Mod to the E3 Curated Mod List

Thank you for contributing to the *Main Sequence* modding community! You don't need to fork this repository or write YAML by hand — just fill out our submission form and our GitHub Action will validate your release and open a Pull Request automatically.

## Requirements

Your mod repository **must** be publicly hosted on GitHub and publish GitHub Releases supporting **either**:

1. **E3 Format (Recommended — prioritized by E3)**: Attach an `e3.yml` file to each GitHub Release alongside your `.zip` archive:
   ```yaml
   # Required fields
   name: "My Awesome Mod"
   version: "1.0.0"
   game-versions:
     - "0.1.6"
   zip: "MyAwesomeMod-v1.0.0.zip"
   sha-256: "<64-char lowercase hex SHA-256 of the zip>"
   size: 12345

   # Optional fields
   description: "Short summary of what your mod does."
   icon: "icon.png" # Release asset filename or direct https:// image URL
   authors:
     - "YourName"
   dependencies:
     - repo: "xxalex3xx97/MSCore"
       version: ">= 0.5.0"   # Exact ("1.0.0") or semver range (">= 0.5.0", "< 2.0.0", "^1.0", "*")
   preserve-files:
     - "*.ini"
     - "config.json"
   changelog: "Initial release."
   ```
2. **MSCore Format (Fallback)**: Follow the [MSCore mod author specification](https://github.com/xxalex3xx97/MSCore#for-mod-authors) by shipping `Mods/<ModName>/mscore.mod` inside your zip and attaching `manifest.txt` + your `.zip` to each GitHub Release.

## Submitting Your Mod (Recommended — No Fork Needed)

1. Open the **[Submit a Mod form](https://github.com/Elvenide/E3ModManagerModList/issues/new?template=submit-mod.yml)**.
2. Enter your **Mod Name**, **Author(s)**, **GitHub Repository** (`owner/repo` or full GitHub URL), and an optional short description.
3. Submit the issue. Automated CI will immediately:
   - Verify your repository isn't already listed
   - Check that your latest GitHub Release ships a valid `e3.yml` or MSCore `manifest.txt` + matching `.zip`
   - Automatically generate `mods/<your-mod>.yml` and open a Pull Request for maintainer review!
4. Once approved and merged, your mod will appear automatically in the E3 Mod Browser.

---

### Alternative: Manual Pull Request
If you prefer to submit a PR manually, add a `.yml` file inside `mods/` with `name`, `authors` (string or list), and `repo`, then [open a Pull Request](https://github.com/Elvenide/E3ModManagerModList/compare) against `main`.
