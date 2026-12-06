# Security Policy

**English** | [ภาษาไทย](SECURITY.th.md)

## Supported Versions & Scope

This policy covers the metadata, instance recipes, and preview artwork in `NiRUNELEM/imugi-instances` (`main` branch):

| Component | Supported | Notes |
| :--- | :--- | :--- |
| `instances_catalog.json` | Yes (`main`) | Active catalog index (`imugi-instance-catalog-v1`) for Imugi Hub `v1.x` (`v1.1.2+`) |
| `games/<game_key>/<server>.json` | Yes (`main`) | Declarative instance recipes (`addon` / `file_override` / `generic_unity`) |
| `games/<game_key>/assets/*` | Yes (`main`) | Optional cover (`<= 50 MB`, `16384px`) and icon (`<= 8 MB`, `2048px`) artwork |

This repository contains configuration metadata and artwork only. It never ships game executables, game archives, decryption keys, or language packs.

## Verified Security Controls

All catalog manifests, recipes, and artwork from this repository are validated client-side by Imugi Hub before ingestion or execution:

- **HTTPS-Only Origin Isolation:** Remote catalog sources must use `https://` (`http://` is rejected). An `https://` catalog cannot pivot to local `file://` or `http://` resources (`enforce_origin_isolation`).
- **Anti-SSRF & Redirect Guards:** URL validation blocks backslashes, control characters, whitespace, embedded credentials (`@`), private/loopback/link-local/CGNAT IP ranges (including IPv4-mapped IPv6 and non-canonical hex/octal/decimal notations), and re-validates every HTTP redirect hop (max 5 hops, TLS 1.2+, 2 MB metadata cap).
- **Same-Host Recipe & Artwork Pinning:** Relative or absolute `recipe_file`, `cover_file`, and `icon_file` references are pinned to the catalog's origin host and reject `..` path traversal segments.
- **Mixed-Slash UNC & Device Path Blocking:** Storage and target paths reject UNC shares and Windows device namespaces (`\\host\share`, `/\`, `\/`, `/?/unc/`, `\\.\`, `/??/`) as well as protected Windows system folders (`\Windows`, `\System32`, `\SysWOW64`, `\ProgramData`).
- **Strict Recipe & Path Validation:**
  - `GameInstance::validate()` enforces ASCII alphanumeric/`-`/`_` instance IDs, allowlisted drivers (`addon`, `file_override`, `generic_unity`, `launcher_only`), single-segment `data_dir_name` (no `/`, `\`, `..`, `:`, or NUL), and `safe_child_path` checks on `backup_dir` and `launcher_config_file`.
  - Imported recipes strip local machine fields (`game_dir`, `game_exe`, `launcher_exe`, `languages`) and reset `backup_dir` to `"backup"`.
  - `validate_recipe_exe_names` and `validate_launcher_exe` block shell metacharacters, path separators, Windows system directories, and LOLBins (`cmd`, `powershell`, `pwsh`, `mshta`, `rundll32`, `regsvr32`, `msiexec`, `certutil`, etc.).
- **Artwork Validation & Custom Precedence:** Bundled icons and covers are decoded and size/dimension-checked before caching under `assets/shared/`, and never overwrite user-customized artwork in `custom/`.

## Non-Goals & User Trust Boundaries

- **Recipe Authenticity:** Catalog and recipe JSON files are fetched over HTTPS from the configured source repository without detached cryptographic signatures. If you add third-party catalog URLs in **Settings > Sources > Instances**, you are responsible for trusting that repository maintainer.
- **Game Client Binaries:** Recipes declare target `executable_name` and `launcher_exe_name` values. Imugi Hub verifies that resolved executables are local `.exe` files outside Windows system folders and not LOLBins, but it does not verify Authenticode signatures of third-party game clients.
- **Zero Injection & Read-Only Safety:** Imugi Hub and its instance recipes use zero DLL injection, zero kernel drivers, and zero Windows Registry modifications for patching. Live game files are backed up by SHA-256 content-addressed blobs before any patch commit.

## Reporting a Vulnerability

If you discover a security issue in `instances_catalog.json`, a recipe schema, or catalog ingestion behavior:

- **Private Security Report (Preferred):** Open a GitHub Security Advisory at [https://github.com/NiRUNELEM/imugi-instances/security/advisories/new](https://github.com/NiRUNELEM/imugi-instances/security/advisories/new).
- **Non-Sensitive Schema / Path Bugs:** Open a standard issue at [https://github.com/NiRUNELEM/imugi-instances/issues](https://github.com/NiRUNELEM/imugi-instances/issues).

Please include the affected file path, reproduction steps, and observed vs expected behavior. Never upload game binaries, game archives, decryption keys, personal local paths, or `.release-keys/`.
