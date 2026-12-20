#!/usr/bin/env python3
"""Static schema and parity validator for Imugi Instances catalog and recipes.

Game version detection runs entirely on the user client using each recipe's
declarative `local_version_probe` and optional `remote_version_probe` config.
This repository stores static finished recipes only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

VALID_LOCAL_PROBE_KINDS = {
    "auto",
    "addon",
    "yooasset_manifest",
    "unity_ggm",
    "steam_acf",
    "json_file",
    "regex_file",
    "pe_version",
    "file_sha256",
    "static",
}
VALID_REMOTE_PROBE_KINDS = {
    "none",
    "offline",
    "client_log",
    "http_json",
    "http_regex",
    "http_header",
}
VALID_HTTP_METHODS = {"GET", "POST", "HEAD"}
FORBIDDEN_HTTP_HEADERS = {
    "host",
    "cookie",
    "set-cookie",
    "authorization",
    "proxy-authorization",
    "content-length",
    "transfer-encoding",
    "connection",
    "upgrade",
}
MAX_REMOTE_HEADERS = 6
MAX_REMOTE_HEADER_LEN = 256
MAX_REMOTE_BODY_BYTES = 1024
MIN_CACHE_TTL_SECS = 300
MAX_CACHE_TTL_SECS = 86400
FORBIDDEN_CATALOG_KEYS = {
    "latest_game_version",
    "latest_game_version_updated_at",
    "latest_known_game_version",
    "latest_known_game_build_time",
    "detected_game_version",
    "detected_stream_version",
    "detected_client_version",
    "detected_game_build_time",
    "detected_remote_version",
    "detected_remote_build_time",
    "custom_version_probe",
}
REQUIRED_CATALOG_RECIPE_FIELDS = (
    "id",
    "game_key",
    "server",
    "display_name",
    "executable_name",
    "package_driver",
    "recipe_version",
    "recipe_file",
)
REQUIRED_RECIPE_FIELDS = (
    "id",
    "game_key",
    "server",
    "display_name",
    "pack_version",
    "package_driver",
    "executable_name",
    "data_dir_name",
)


def is_forbidden_key(key: str) -> bool:
    return key in FORBIDDEN_CATALOG_KEYS or key.startswith(("latest_game_version", "detected_"))


ALLOWED_USER_ROOT_TOKENS = {
    "$LOCALAPPDATALOW",
    "$LOCALAPPDATA",
    "$APPDATA",
    "$DOCUMENTS",
}


def is_safe_rel_path(
    raw: str,
    *,
    allow_filename_wildcard: bool = False,
    allow_user_roots: bool = False,
) -> bool:
    if not isinstance(raw, str) or not raw.strip():
        return False
    if "\x00" in raw or raw.startswith(("/", "\\")):
        return False
    norm = raw.replace("\\", "/").strip()
    if norm.startswith("$"):
        if not allow_user_roots or "/" not in norm:
            return False
        head, tail = norm.split("/", 1)
        if head.upper() not in ALLOWED_USER_ROOT_TOKENS or not tail.strip():
            return False
        norm = tail.strip()
    if not norm or norm.startswith("/") or norm.endswith("/") or ":" in norm:
        return False
    parts = norm.split("/")
    if any(p in {"", ".", ".."} for p in parts):
        return False
    if allow_filename_wildcard:
        if any("*" in p or "?" in p for p in parts[:-1]):
            return False
        if "?" in parts[-1]:
            return False
        if parts[-1].count("*") > 1:
            return False
    elif any("*" in p or "?" in p for p in parts):
        return False
    return True


def validate_regex_pattern(
    pat: Any, ctx: str, field: str, errors: list[str], *, required: bool = False
) -> None:
    if pat is None or (isinstance(pat, str) and not pat.strip()):
        if required:
            errors.append(f"{ctx}: {field} is required")
        return
    if not isinstance(pat, str):
        errors.append(f"{ctx}: {field} must be a string")
        return
    try:
        re.compile(pat)
    except re.error as exc:
        errors.append(f"{ctx}: invalid {field} ({exc})")


def validate_remote_headers_and_body(probe: dict[str, Any], ctx: str, errors: list[str]) -> None:
    headers = probe.get("headers")
    if headers is not None:
        if not isinstance(headers, dict):
            errors.append(f"{ctx}: remote_version_probe.headers must be an object")
        else:
            if len(headers) > MAX_REMOTE_HEADERS:
                errors.append(f"{ctx}: remote_version_probe.headers exceeds max {MAX_REMOTE_HEADERS} entries")
            for k, v in headers.items():
                if not isinstance(k, str) or not isinstance(v, str) or not k.strip():
                    errors.append(
                        f"{ctx}: remote_version_probe.headers keys must be non-empty strings and values must be strings"
                    )
                    continue
                if any(ch in k or ch in v for ch in ("\r", "\n", "\x00")):
                    errors.append(f"{ctx}: remote_version_probe.headers contains control characters")
                if k.strip().lower() in FORBIDDEN_HTTP_HEADERS:
                    errors.append(f"{ctx}: forbidden remote_version_probe header '{k}'")
                if len(k) > MAX_REMOTE_HEADER_LEN or len(v) > MAX_REMOTE_HEADER_LEN:
                    errors.append(
                        f"{ctx}: remote_version_probe header '{k}' exceeds {MAX_REMOTE_HEADER_LEN} chars"
                    )
    body = probe.get("body")
    if body is not None:
        if not isinstance(body, str):
            errors.append(f"{ctx}: remote_version_probe.body must be a string")
        elif len(body.encode("utf-8")) > MAX_REMOTE_BODY_BYTES:
            errors.append(f"{ctx}: remote_version_probe.body exceeds {MAX_REMOTE_BODY_BYTES} bytes")


def load_json_no_bom(path: Path) -> Any:
    raw_bytes = path.read_bytes()
    if raw_bytes.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"{path}: unexpected UTF-8 BOM")
    return json.loads(raw_bytes.decode("utf-8"))


def validate_local_probe(probe: Any, ctx: str, errors: list[str]) -> None:
    if probe is None:
        return
    if not isinstance(probe, dict):
        errors.append(f"{ctx}: local_version_probe must be an object")
        return
    kind = str(probe.get("kind", "")).strip().lower()
    if kind not in VALID_LOCAL_PROBE_KINDS:
        errors.append(f"{ctx}: unsupported local_version_probe.kind '{kind}'")
        return
    rel = probe.get("path")
    allow_roots = kind in {"json_file", "regex_file"}
    if rel is not None and str(rel).strip() and not is_safe_rel_path(str(rel), allow_user_roots=allow_roots):
        errors.append(f"{ctx}: unsafe local_version_probe.path '{rel}'")
    if kind == "json_file" and (not rel or not str(probe.get("json_path", "")).strip()):
        errors.append(f"{ctx}: json_file probe requires path and json_path")
    if kind == "regex_file" and not rel:
        errors.append(f"{ctx}: regex_file probe requires path")
    if kind == "static" and not str(probe.get("value", "")).strip():
        errors.append(f"{ctx}: static probe requires value")
    validate_regex_pattern(probe.get("pattern"), ctx, "local_version_probe.pattern", errors)


def validate_remote_probe(probe: Any, ctx: str, errors: list[str]) -> None:
    if probe is None:
        return
    if not isinstance(probe, dict):
        errors.append(f"{ctx}: remote_version_probe must be an object")
        return
    kind = str(probe.get("kind", "")).strip().lower()
    if kind not in VALID_REMOTE_PROBE_KINDS:
        errors.append(f"{ctx}: unsupported remote_version_probe.kind '{kind}'")
        return
    ttl = probe.get("cache_ttl_secs")
    if ttl is not None:
        if (
            isinstance(ttl, bool)
            or not isinstance(ttl, int)
            or not (MIN_CACHE_TTL_SECS <= ttl <= MAX_CACHE_TTL_SECS)
        ):
            errors.append(
                f"{ctx}: remote_version_probe.cache_ttl_secs must be an integer between "
                f"{MIN_CACHE_TTL_SECS} and {MAX_CACHE_TTL_SECS}"
            )
    if kind in {"none", "offline"}:
        return
    if kind == "client_log":
        rel = probe.get("path")
        if not isinstance(rel, str) or not is_safe_rel_path(
            rel, allow_filename_wildcard=True, allow_user_roots=True
        ):
            errors.append(
                f"{ctx}: client_log probe requires a safe relative or user-root path (wildcard allowed in filename only)"
            )
        validate_regex_pattern(
            probe.get("pattern"), ctx, "remote_version_probe.pattern", errors, required=True
        )
        return
    url = str(probe.get("url", "")).strip()
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        errors.append(f"{ctx}: remote_version_probe.url must be a valid https:// URL")
    method = str(probe.get("method", "GET")).strip().upper()
    if method not in VALID_HTTP_METHODS:
        errors.append(f"{ctx}: unsupported remote_version_probe.method '{method}'")
    validate_remote_headers_and_body(probe, ctx, errors)
    validate_regex_pattern(
        probe.get("pattern"),
        ctx,
        "remote_version_probe.pattern",
        errors,
        required=(kind == "http_regex"),
    )


def validate_catalog(root: Path) -> tuple[int, list[str]]:
    errors: list[str] = []
    catalog_path = root / "instances_catalog.json"
    if not catalog_path.is_file():
        return 0, [f"Missing catalog file: {catalog_path}"]
    try:
        catalog = load_json_no_bom(catalog_path)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return 0, [f"Failed to parse {catalog_path}: {exc}"]

    if not isinstance(catalog, dict) or not isinstance(catalog.get("recipes"), list):
        return 0, [f"{catalog_path}: root must be an object with a 'recipes' array"]

    seen_ids: set[str] = set()
    referenced_files: set[Path] = set()

    for idx, entry in enumerate(catalog["recipes"]):
        ctx = f"instances_catalog.json:recipes[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{ctx}: entry must be an object")
            continue
        for key in entry:
            if is_forbidden_key(str(key)):
                errors.append(f"{ctx}: forbidden mutable/local field '{key}' in static catalog")
        for field in REQUIRED_CATALOG_RECIPE_FIELDS:
            if not str(entry.get(field, "")).strip():
                errors.append(f"{ctx}: missing required field '{field}'")

        rid = str(entry.get("id", "")).strip()
        if rid in seen_ids:
            errors.append(f"{ctx}: duplicate recipe id '{rid}'")
        seen_ids.add(rid)

        rel_recipe = str(entry.get("recipe_file", "")).strip()
        if not is_safe_rel_path(rel_recipe):
            errors.append(f"{ctx}: unsafe recipe_file '{rel_recipe}'")
            continue
        recipe_path = (root / rel_recipe).resolve()
        referenced_files.add(recipe_path)
        if not recipe_path.is_file():
            errors.append(f"{ctx}: recipe_file not found: {rel_recipe}")
            continue

        for asset_field in ("cover_file", "icon_file"):
            asset_rel = entry.get(asset_field)
            if asset_rel:
                if not is_safe_rel_path(str(asset_rel)) or not (root / str(asset_rel)).is_file():
                    errors.append(f"{ctx}: missing or unsafe {asset_field} '{asset_rel}'")

        try:
            recipe = load_json_no_bom(recipe_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{rel_recipe}: failed to parse JSON ({exc})")
            continue
        if not isinstance(recipe, dict):
            errors.append(f"{rel_recipe}: root must be an object")
            continue

        for key in recipe:
            if is_forbidden_key(str(key)):
                errors.append(f"{rel_recipe}: forbidden mutable/local field '{key}' in static recipe")
        for field in REQUIRED_RECIPE_FIELDS:
            if not str(recipe.get(field, "")).strip():
                errors.append(f"{rel_recipe}: missing required field '{field}'")

        for local_only in ("game_dir", "game_exe", "launcher_exe"):
            if recipe.get(local_only) is not None:
                errors.append(f"{rel_recipe}: machine-local field '{local_only}' must be null")

        if recipe.get("id") != rid:
            errors.append(f"{rel_recipe}: id '{recipe.get('id')}' != catalog id '{rid}'")
        if recipe.get("pack_version") != entry.get("recipe_version"):
            errors.append(
                f"{rel_recipe}: pack_version '{recipe.get('pack_version')}' != catalog recipe_version '{entry.get('recipe_version')}'"
            )
        if recipe.get("executable_name") != entry.get("executable_name"):
            errors.append(
                f"{rel_recipe}: executable_name '{recipe.get('executable_name')}' != catalog '{entry.get('executable_name')}'"
            )

        validate_local_probe(recipe.get("local_version_probe"), rel_recipe, errors)
        validate_remote_probe(recipe.get("remote_version_probe"), rel_recipe, errors)

    games_dir = root / "games"
    if games_dir.is_dir():
        for jf in sorted(games_dir.rglob("*.json")):
            if jf.resolve() not in referenced_files:
                errors.append(f"Orphan recipe JSON not listed in instances_catalog.json: {jf.relative_to(root)}")

    return len(catalog["recipes"]), errors


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate static Imugi Instances catalog and recipes.")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent), help="Catalog root directory")
    ap.add_argument("--check", action="store_true", help="Exit non-zero on validation errors (default behavior)")
    args = ap.parse_args()

    root = Path(args.root).resolve()
    count, errors = validate_catalog(root)
    if errors:
        for err in errors:
            print(f"[ERROR] {err}", file=sys.stderr)
        return 1
    print(f"Validated {count} static recipe(s) in {root / 'instances_catalog.json'}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
