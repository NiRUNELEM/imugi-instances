# Security Policy

**English** | [ภาษาไทย](SECURITY.th.md)

## Supported Scope

| Component | Supported | Notes |
| :--- | :--- | :--- |
| `instances_catalog.json` | Yes (`main`) | Active instance index for Imugi Hub `v1.1.2+` |
| `games/<game_key>/<server>.json` | Yes (`main`) | Declarative instance recipes |
| `games/<game_key>/assets/*` | Yes (`main`) | Optional cover and icon preview artwork |

This repository hosts configuration metadata and preview artwork only — zero executables, game files, or decryption keys.

## Security Model

- **HTTPS-Only & Same-Host Pinning:** Remote catalogs must use `https://` with TLS 1.2+, anti-SSRF IP/DNS/redirect validation, and same-host enforcement for `recipe_file`, `cover_file`, and `icon_file`.
- **Recipe & Path Validation:** Imugi Hub validates instance IDs, allowlisted drivers, single-segment folder names, and safe executable names (blocking path separators, UNC/device paths, system directories, and LOLBins). Local machine paths are stripped from exported/imported recipes.
- **Media Bounds & Custom Precedence:** Artwork is decoded and size/dimension-checked before caching and never overwrites user artwork in `custom/`.

## Trust Boundaries

- Instance recipes are JSON metadata fetched over HTTPS without detached signatures; only subscribe to catalog URLs from maintainers you trust.
- Patching relies on Imugi Hub's non-executable allowlists and SHA-256 backups with zero DLL injection or Registry changes.

## Reporting a Vulnerability

- **Private Report (Preferred):** [Open a Security Advisory](https://github.com/NiRUNELEM/imugi-instances/security/advisories/new)
- **Non-Sensitive Bugs:** [Open a GitHub Issue](https://github.com/NiRUNELEM/imugi-instances/issues)

Never upload game binaries, archives, decryption keys, personal local paths, or `.release-keys/`.
