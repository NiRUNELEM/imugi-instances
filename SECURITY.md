# Security Policy

**English** | [ภาษาไทย](SECURITY.th.md)

## Supported Scope

| Component | Supported | Notes |
| :--- | :--- | :--- |
| `instances_catalog.json` | Yes (`main`) | Active instance catalog index |
| `games/<game_key>/<server>.json` | Yes (`main`) | Declarative instance recipes |
| `games/<game_key>/assets/*` | Yes (`main`) | Optional cover and icon preview artwork |

## Security Model

- **HTTPS & Same-Host Pinning:** Remote catalogs require HTTPS (TLS 1.2+) with anti-SSRF validation and same-host pinning for `recipe_file`, `cover_file`, and `icon_file`.
- **Recipe & Path Validation:** Validates instance IDs, allowlisted drivers, single-segment folders, and safe executable names while blocking traversal, UNC/device paths, system directories, and LOLBins.
- **Media Bounds:** Decodes and size-checks preview artwork before caching without overwriting user files in `custom/`.

## Trust Boundaries

- Instance recipes are JSON metadata fetched over HTTPS without detached signatures; only subscribe to catalogs from maintainers you trust.
- Patching relies on non-executable allowlists and SHA-256 backups with zero DLL injection or Registry changes.

## Reporting a Vulnerability

- **Private Report (Preferred):** [Open a Security Advisory](https://github.com/NiRUNELEM/imugi-instances/security/advisories/new)
- **Non-Sensitive Bugs:** [Open a GitHub Issue](https://github.com/NiRUNELEM/imugi-instances/issues)

Never upload game files, decryption keys, personal local paths, or `.release-keys/`.
