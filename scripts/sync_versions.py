#!/usr/bin/env python3
"""Validate Imugi Instances recipes and sync upstream game versions."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import socket
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

SCHEMA_VERSION = "imugi-instance-catalog-v1"
CATALOG_FILENAME = "instances_catalog.json"
MAX_RESPONSE_BYTES = 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 15
MAX_REDIRECTS = 5
USER_AGENT = "imugi-instances-sync/1.0"

SLUG_RE = re.compile(r"^[A-Za-z0-9_-]+$")
ISO_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
HEADER_NAME_RE = re.compile(r"^[A-Za-z0-9-]+$")

VALID_DRIVERS = frozenset({"addon", "file_override", "generic_unity", "launcher_only"})
VALID_LOCAL_KINDS = frozenset(
    {"auto", "addon", "json_file", "regex_file", "pe_version", "file_sha256", "static"}
)
VALID_LOCAL_KEYS = frozenset({"kind", "path", "json_path", "pattern", "value"})
VALID_REMOTE_KINDS = frozenset({"none", "offline", "http_json", "http_regex", "http_header"})
VALID_REMOTE_KEYS = frozenset(
    {"kind", "url", "method", "body", "headers", "json_path", "pattern", "header_name"}
)
VALID_HTTP_METHODS = frozenset({"GET", "HEAD", "POST"})
BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata",
    }
)
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")
CGNAT_NET = ipaddress.ip_network("100.64.0.0/10")


class ProbeError(RuntimeError):
    """Raised when a remote version probe fails validation or execution."""


def load_json_object(path: Path) -> tuple[dict | None, str | None]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        return None, f"{path}: failed to read file: {exc}"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"{path}: invalid JSON: {exc}"
    if not isinstance(data, dict):
        return None, f"{path}: top-level JSON value must be an object"
    return data, None


def atomic_write_json(path: Path, data: dict) -> None:
    payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def is_non_empty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_iso_utc(value: object, label: str, errors: list[str]) -> None:
    if not is_non_empty_str(value) or not ISO_UTC_RE.match(value):
        errors.append(f"{label}: expected ISO-8601 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ), got {value!r}")
        return
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        errors.append(f"{label}: invalid timestamp {value!r}: {exc}")


def validate_safe_rel_path(
    raw: object,
    label: str,
    errors: list[str],
    *,
    must_exist_under: Path | None = None,
) -> Path | None:
    if not is_non_empty_str(raw):
        errors.append(f"{label}: must be a non-empty relative path string")
        return None
    text = raw.strip()
    if (
        "\x00" in text
        or "\\" in text
        or ":" in text
        or text.startswith("/")
        or "://" in text
    ):
        errors.append(f"{label}: unsafe or non-relative path {raw!r}")
        return None
    parts = PurePosixPath(text).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        errors.append(f"{label}: path traversal or invalid segment in {raw!r}")
        return None
    if must_exist_under is None:
        return None
    root_resolved = must_exist_under.resolve()
    candidate = (root_resolved / Path(*parts)).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        errors.append(f"{label}: resolved path escapes repository root: {raw!r}")
        return None
    if not candidate.is_file():
        errors.append(f"{label}: referenced file does not exist: {raw!r}")
        return None
    return candidate


def validate_exe_or_dir_name(raw: object, label: str, errors: list[str], *, required: bool) -> None:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if required:
            errors.append(f"{label}: required non-empty string")
        return
    if not isinstance(raw, str):
        errors.append(f"{label}: must be a string")
        return
    text = raw.strip()
    if any(ch in text for ch in ("/", "\\", ":", "\x00")) or ".." in text:
        errors.append(f"{label}: invalid path characters in {raw!r}")


def is_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        return is_public_ip(ip_obj.ipv4_mapped)
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in CGNAT_NET:
        return False
    return (
        ip_obj.is_global
        and not ip_obj.is_private
        and not ip_obj.is_loopback
        and not ip_obj.is_link_local
        and not ip_obj.is_multicast
        and not ip_obj.is_reserved
        and not ip_obj.is_unspecified
    )


def validate_https_url(url: object, label: str, *, resolve_dns: bool = False) -> str:
    if not is_non_empty_str(url):
        raise ProbeError(f"{label}: URL must be a non-empty string")
    raw = url.strip()
    if any(ch.isspace() or ord(ch) < 32 for ch in raw) or "<" in raw or ">" in raw:
        raise ProbeError(f"{label}: URL contains whitespace, control characters, or placeholders")
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme.lower() != "https":
        raise ProbeError(f"{label}: only https:// URLs are allowed, got {parsed.scheme!r}")
    if parsed.username is not None or parsed.password is not None:
        raise ProbeError(f"{label}: embedded credentials are not allowed in URLs")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ProbeError(f"{label}: URL is missing a hostname")
    if host in BLOCKED_HOSTNAMES or any(host.endswith(suffix) for suffix in BLOCKED_HOST_SUFFIXES):
        raise ProbeError(f"{label}: blocked local or internal hostname {host!r}")

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if not is_public_ip(ip_literal):
            raise ProbeError(f"{label}: blocked non-public IP literal {host!r}")
    elif resolve_dns:
        port = parsed.port or 443
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise ProbeError(f"{label}: DNS resolution failed for {host!r}: {exc}") from exc
        if not infos:
            raise ProbeError(f"{label}: DNS returned no addresses for {host!r}")
        for info in infos:
            addr_str = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr_str)
            except ValueError as exc:
                raise ProbeError(f"{label}: invalid resolved IP {addr_str!r}") from exc
            if not is_public_ip(resolved_ip):
                raise ProbeError(f"{label}: hostname {host!r} resolved to blocked IP {addr_str!r}")
    return raw


def validate_local_probe(probe: object, label: str, errors: list[str]) -> None:
    if probe is None:
        return
    if not isinstance(probe, dict):
        errors.append(f"{label}: must be a JSON object")
        return
    unknown = sorted(set(probe.keys()) - VALID_LOCAL_KEYS)
    if unknown:
        errors.append(f"{label}: unknown keys {unknown}")
    kind = probe.get("kind")
    if not isinstance(kind, str) or kind not in VALID_LOCAL_KINDS:
        errors.append(f"{label}.kind: must be one of {sorted(VALID_LOCAL_KINDS)}, got {kind!r}")
        return
    if probe.get("path") is not None:
        validate_safe_rel_path(probe.get("path"), f"{label}.path", errors)
    if kind == "json_file":
        if probe.get("path") is None:
            errors.append(f"{label}.path: required for kind='json_file'")
        if not is_non_empty_str(probe.get("json_path")):
            errors.append(f"{label}.json_path: required non-empty string for kind='json_file'")
    elif kind == "regex_file":
        if probe.get("path") is None:
            errors.append(f"{label}.path: required for kind='regex_file'")
        pattern = probe.get("pattern")
        if pattern is not None:
            if not is_non_empty_str(pattern):
                errors.append(f"{label}.pattern: must be a non-empty string when set")
            else:
                try:
                    re.compile(pattern)
                except re.error as exc:
                    errors.append(f"{label}.pattern: invalid regex: {exc}")
    elif kind == "static":
        if not is_non_empty_str(probe.get("value")):
            errors.append(f"{label}.value: required non-empty string for kind='static'")


def validate_remote_probe(probe: object, label: str, errors: list[str]) -> None:
    if probe is None:
        return
    if not isinstance(probe, dict):
        errors.append(f"{label}: must be a JSON object")
        return
    unknown = sorted(set(probe.keys()) - VALID_REMOTE_KEYS)
    if unknown:
        errors.append(f"{label}: unknown keys {unknown}")
    kind = probe.get("kind")
    if not isinstance(kind, str) or kind not in VALID_REMOTE_KINDS:
        errors.append(f"{label}.kind: must be one of {sorted(VALID_REMOTE_KINDS)}, got {kind!r}")
        return
    method = probe.get("method")
    if method is not None:
        if not isinstance(method, str) or method.upper() not in VALID_HTTP_METHODS:
            errors.append(f"{label}.method: must be one of {sorted(VALID_HTTP_METHODS)}")
    headers = probe.get("headers")
    if headers is not None:
        if not isinstance(headers, dict) or not all(
            is_non_empty_str(k) and isinstance(v, str) for k, v in headers.items()
        ):
            errors.append(f"{label}.headers: must be an object mapping header names to strings")
    body = probe.get("body")
    if body is not None and not isinstance(body, str):
        errors.append(f"{label}.body: must be a string or null")
    if kind in ("none", "offline"):
        return
    try:
        validate_https_url(probe.get("url"), f"{label}.url", resolve_dns=False)
    except ProbeError as exc:
        errors.append(str(exc))
    if kind == "http_json":
        if not is_non_empty_str(probe.get("json_path")):
            errors.append(f"{label}.json_path: required non-empty string for kind='http_json'")
    elif kind == "http_regex":
        pattern = probe.get("pattern")
        if not is_non_empty_str(pattern):
            errors.append(f"{label}.pattern: required non-empty regex for kind='http_regex'")
        else:
            try:
                compiled = re.compile(pattern)
                if compiled.groups < 1:
                    errors.append(f"{label}.pattern: regex must include at least one capture group")
            except re.error as exc:
                errors.append(f"{label}.pattern: invalid regex: {exc}")
    elif kind == "http_header":
        header_name = probe.get("header_name")
        if header_name is not None:
            if not is_non_empty_str(header_name) or not HEADER_NAME_RE.match(header_name.strip()):
                errors.append(f"{label}.header_name: invalid HTTP header name {header_name!r}")


def validate_recipe(
    repo_root: Path,
    recipe_path: Path,
    entry: dict,
    errors: list[str],
) -> dict | None:
    rel_label = recipe_path.relative_to(repo_root).as_posix()
    recipe, err = load_json_object(recipe_path)
    if err is not None or recipe is None:
        errors.append(err or f"{rel_label}: failed to load recipe")
        return None

    rec_id = recipe.get("id")
    if not is_non_empty_str(rec_id) or not SLUG_RE.match(rec_id):
        errors.append(f"{rel_label}.id: must match [A-Za-z0-9_-]+")
    elif rec_id != entry.get("id"):
        errors.append(f"{rel_label}.id: {rec_id!r} does not match catalog id {entry.get('id')!r}")

    if not is_non_empty_str(recipe.get("display_name")):
        errors.append(f"{rel_label}.display_name: required non-empty string")

    pack_ver = recipe.get("pack_version")
    if not is_non_empty_str(pack_ver):
        errors.append(f"{rel_label}.pack_version: required non-empty string")
    elif pack_ver != entry.get("recipe_version"):
        errors.append(
            f"{rel_label}.pack_version ({pack_ver!r}) != catalog recipe_version ({entry.get('recipe_version')!r})"
        )

    driver = recipe.get("package_driver")
    if not isinstance(driver, str) or driver not in VALID_DRIVERS:
        errors.append(f"{rel_label}.package_driver: must be one of {sorted(VALID_DRIVERS)}")
    elif driver != entry.get("package_driver"):
        errors.append(
            f"{rel_label}.package_driver ({driver!r}) != catalog package_driver ({entry.get('package_driver')!r})"
        )

    if driver == "addon":
        addon = recipe.get("patcher_addon")
        if not is_non_empty_str(addon) or not SLUG_RE.match(addon):
            errors.append(f"{rel_label}.patcher_addon: required valid slug for package_driver='addon'")

    validate_exe_or_dir_name(
        recipe.get("executable_name"),
        f"{rel_label}.executable_name",
        errors,
        required=driver != "launcher_only",
    )
    if recipe.get("executable_name") != entry.get("executable_name"):
        errors.append(
            f"{rel_label}.executable_name ({recipe.get('executable_name')!r}) "
            f"!= catalog executable_name ({entry.get('executable_name')!r})"
        )
    validate_exe_or_dir_name(
        recipe.get("data_dir_name"),
        f"{rel_label}.data_dir_name",
        errors,
        required=driver == "generic_unity",
    )

    for local_field in ("game_dir", "game_exe", "launcher_exe"):
        if recipe.get(local_field) is not None:
            errors.append(f"{rel_label}.{local_field}: machine-local path must be null in shared recipes")

    for asset_field in ("cover_file", "icon_file"):
        if recipe.get(asset_field) is not None:
            validate_safe_rel_path(
                recipe.get(asset_field),
                f"{rel_label}.{asset_field}",
                errors,
                must_exist_under=repo_root,
            )
        if recipe.get(asset_field) != entry.get(asset_field):
            errors.append(
                f"{rel_label}.{asset_field} ({recipe.get(asset_field)!r}) "
                f"!= catalog {asset_field} ({entry.get(asset_field)!r})"
            )

    for asset_ver_field in ("cover_version", "icon_version"):
        if recipe.get(asset_ver_field) != entry.get(asset_ver_field):
            errors.append(
                f"{rel_label}.{asset_ver_field} ({recipe.get(asset_ver_field)!r}) "
                f"!= catalog {asset_ver_field} ({entry.get(asset_ver_field)!r})"
            )

    pkg_sources = recipe.get("package_sources")
    if pkg_sources is not None:
        if not isinstance(pkg_sources, list):
            errors.append(f"{rel_label}.package_sources: must be a list of HTTPS URLs")
        else:
            for idx, src in enumerate(pkg_sources):
                try:
                    validate_https_url(src, f"{rel_label}.package_sources[{idx}]")
                except ProbeError as exc:
                    errors.append(str(exc))

    for url_field in ("channel_url", "remote_catalog_url", "remote_version_url"):
        val = recipe.get(url_field)
        if val is not None:
            try:
                validate_https_url(val, f"{rel_label}.{url_field}")
            except ProbeError as exc:
                errors.append(str(exc))

    rec_ver = recipe.get("latest_game_version")
    cat_ver = entry.get("latest_game_version")
    if rec_ver is not None and not is_non_empty_str(rec_ver):
        errors.append(f"{rel_label}.latest_game_version: must be a non-empty string when present")
    if rec_ver != cat_ver:
        errors.append(
            f"{rel_label}.latest_game_version ({rec_ver!r}) != catalog latest_game_version ({cat_ver!r})"
        )

    rec_ts = recipe.get("latest_game_version_updated_at")
    cat_ts = entry.get("latest_game_version_updated_at")
    if rec_ts is not None:
        validate_iso_utc(rec_ts, f"{rel_label}.latest_game_version_updated_at", errors)
    if rec_ts != cat_ts:
        errors.append(
            f"{rel_label}.latest_game_version_updated_at ({rec_ts!r}) "
            f"!= catalog latest_game_version_updated_at ({cat_ts!r})"
        )

    validate_local_probe(recipe.get("local_version_probe"), f"{rel_label}.local_version_probe", errors)
    validate_remote_probe(recipe.get("remote_version_probe"), f"{rel_label}.remote_version_probe", errors)
    return recipe


def validate_repository(repo_root: Path) -> tuple[dict | None, list[tuple[dict, Path, dict]], list[str]]:
    errors: list[str] = []
    catalog_path = repo_root / CATALOG_FILENAME
    catalog, err = load_json_object(catalog_path)
    if err is not None or catalog is None:
        return None, [], [err or f"{CATALOG_FILENAME}: missing or invalid"]

    if catalog.get("schema_version") != SCHEMA_VERSION:
        errors.append(
            f"{CATALOG_FILENAME}.schema_version: expected {SCHEMA_VERSION!r}, got {catalog.get('schema_version')!r}"
        )
    if not is_non_empty_str(catalog.get("catalog_name")):
        errors.append(f"{CATALOG_FILENAME}.catalog_name: required non-empty string")

    recipes_list = catalog.get("recipes")
    if not isinstance(recipes_list, list) or not recipes_list:
        errors.append(f"{CATALOG_FILENAME}.recipes: must be a non-empty array")
        return catalog, [], errors

    seen_ids: set[str] = set()
    referenced_paths: set[Path] = set()
    loaded_recipes: list[tuple[dict, Path, dict]] = []

    for idx, entry in enumerate(recipes_list):
        prefix = f"{CATALOG_FILENAME}.recipes[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{prefix}: entry must be a JSON object")
            continue
        rec_id = entry.get("id")
        if not is_non_empty_str(rec_id) or not SLUG_RE.match(rec_id):
            errors.append(f"{prefix}.id: required slug matching [A-Za-z0-9_-]+")
        else:
            low = rec_id.lower()
            if low in seen_ids:
                errors.append(f"{prefix}.id: duplicate recipe id {rec_id!r}")
            seen_ids.add(low)

        if not is_non_empty_str(entry.get("display_name")):
            errors.append(f"{prefix}.display_name: required non-empty string")
        if not is_non_empty_str(entry.get("recipe_version")):
            errors.append(f"{prefix}.recipe_version: required non-empty string")
        driver = entry.get("package_driver")
        if not isinstance(driver, str) or driver not in VALID_DRIVERS:
            errors.append(f"{prefix}.package_driver: must be one of {sorted(VALID_DRIVERS)}")

        if entry.get("latest_game_version") is not None and not is_non_empty_str(entry.get("latest_game_version")):
            errors.append(f"{prefix}.latest_game_version: must be a non-empty string when present")
        if entry.get("latest_game_version_updated_at") is not None:
            validate_iso_utc(entry.get("latest_game_version_updated_at"), f"{prefix}.latest_game_version_updated_at", errors)

        for asset_field in ("cover_file", "icon_file"):
            if entry.get(asset_field) is not None:
                validate_safe_rel_path(
                    entry.get(asset_field),
                    f"{prefix}.{asset_field}",
                    errors,
                    must_exist_under=repo_root,
                )

        recipe_path = validate_safe_rel_path(
            entry.get("recipe_file"),
            f"{prefix}.recipe_file",
            errors,
            must_exist_under=repo_root,
        )
        if recipe_path is not None:
            referenced_paths.add(recipe_path)
            recipe_doc = validate_recipe(repo_root, recipe_path, entry, errors)
            if recipe_doc is not None:
                loaded_recipes.append((entry, recipe_path, recipe_doc))

    games_dir = repo_root / "games"
    if games_dir.is_dir():
        for json_file in sorted(games_dir.rglob("*.json")):
            resolved = json_file.resolve()
            if resolved not in referenced_paths:
                rel = json_file.relative_to(repo_root).as_posix()
                errors.append(f"{rel}: recipe file under games/ is not listed in {CATALOG_FILENAME}")

    return catalog, loaded_recipes, errors


def extract_json_pointer(doc: object, pointer: str) -> object:
    cur = doc
    if pointer == "":
        return cur
    if pointer.startswith("/"):
        tokens = [tok.replace("~1", "/").replace("~0", "~") for tok in pointer[1:].split("/")]
    else:
        tokens = [tok for tok in pointer.split(".") if tok]
    for tok in tokens:
        if isinstance(cur, dict):
            if tok not in cur:
                raise ProbeError(f"JSON path segment {tok!r} not found in object")
            cur = cur[tok]
        elif isinstance(cur, list):
            if not tok.isdigit() or (len(tok) > 1 and tok.startswith("0")):
                raise ProbeError(f"Invalid array index {tok!r} in JSON path")
            idx = int(tok)
            if idx >= len(cur):
                raise ProbeError(f"Array index {idx} out of bounds")
            cur = cur[idx]
        else:
            raise ProbeError(f"Cannot traverse into scalar at segment {tok!r}")
    return cur


def sanitize_version(raw: object, label: str) -> str:
    if isinstance(raw, bool) or raw is None or isinstance(raw, (dict, list)):
        raise ProbeError(f"{label}: extracted value is not a scalar version: {raw!r}")
    text = str(raw).strip()
    if not text or len(text) > 128 or any(ord(ch) < 32 for ch in text):
        raise ProbeError(f"{label}: extracted version is empty, too long, or contains control characters")
    return text


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, max_redirects: int = MAX_REDIRECTS) -> None:
        super().__init__()
        self._max_redirects = max_redirects
        self._count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._count += 1
        if self._count > self._max_redirects:
            raise ProbeError(f"Exceeded maximum redirect count ({self._max_redirects})")
        target = urllib.parse.urljoin(req.full_url, newurl)
        safe_target = validate_https_url(target, "redirect", resolve_dns=True)
        redirected = super().redirect_request(req, fp, code, msg, headers, safe_target)
        if redirected is not None:
            old_host = urllib.parse.urlsplit(req.full_url).hostname
            new_host = urllib.parse.urlsplit(safe_target).hostname
            if old_host != new_host:
                for sensitive in ("Authorization", "Cookie"):
                    redirected.remove_header(sensitive)
        return redirected


def fetch_https(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    body: str | None = None,
) -> tuple[bytes, dict[str, str]]:
    safe_url = validate_https_url(url, "remote_version_probe.url", resolve_dns=True)
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    data = body.encode("utf-8") if body is not None else None
    req = urllib.request.Request(safe_url, data=data, headers=req_headers, method=method.upper())
    opener = urllib.request.build_opener(_SafeRedirectHandler())
    try:
        with opener.open(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            payload = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(payload) > MAX_RESPONSE_BYTES:
                raise ProbeError(f"Response exceeded {MAX_RESPONSE_BYTES} byte limit")
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return payload, resp_headers
    except urllib.error.HTTPError as exc:
        raise ProbeError(f"HTTP {exc.code} fetching {safe_url}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise ProbeError(f"Network error fetching {safe_url}: {exc.reason}") from exc


def execute_remote_probe(probe: dict, recipe_id: str) -> str | None:
    kind = probe.get("kind")
    if kind in ("none", "offline"):
        return None
    url = probe["url"]
    method = str(probe.get("method") or ("HEAD" if kind == "http_header" else "GET")).upper()
    headers = probe.get("headers") if isinstance(probe.get("headers"), dict) else None
    body = probe.get("body") if isinstance(probe.get("body"), str) else None

    if kind == "http_json":
        payload, _ = fetch_https(url, method=method, headers=headers, body=body)
        try:
            parsed = json.loads(payload.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProbeError(f"{recipe_id}: response is not valid UTF-8 JSON: {exc}") from exc
        extracted = extract_json_pointer(parsed, probe["json_path"])
        return sanitize_version(extracted, f"{recipe_id}.http_json")

    if kind == "http_regex":
        payload, _ = fetch_https(url, method=method, headers=headers, body=body)
        text = payload.decode("utf-8", errors="replace")
        match = re.search(probe["pattern"], text)
        if match is None:
            raise ProbeError(f"{recipe_id}: regex pattern did not match response body")
        return sanitize_version(match.group(1), f"{recipe_id}.http_regex")

    if kind == "http_header":
        try:
            _, resp_headers = fetch_https(url, method=method, headers=headers, body=body)
        except ProbeError as exc:
            if method == "HEAD" and "HTTP 405" in str(exc):
                _, resp_headers = fetch_https(url, method="GET", headers=headers, body=body)
            else:
                raise
        target_name = probe.get("header_name")
        candidates = [target_name.strip().lower()] if is_non_empty_str(target_name) else ["etag", "last-modified"]
        for cand in candidates:
            val = resp_headers.get(cand)
            if is_non_empty_str(val):
                cleaned = val.strip()
                if cand == "etag":
                    if cleaned.startswith("W/"):
                        cleaned = cleaned[2:].strip()
                    cleaned = cleaned.strip('"')
                return sanitize_version(cleaned, f"{recipe_id}.http_header")
        raise ProbeError(f"{recipe_id}: none of headers {candidates} present in response")

    raise ProbeError(f"{recipe_id}: unsupported remote_version_probe kind {kind!r}")


def set_version_fields(obj: dict, anchor_key: str, version: str, timestamp: str) -> dict:
    updated: dict = {}
    inserted = False
    for key, val in obj.items():
        if key in ("latest_game_version", "latest_game_version_updated_at"):
            continue
        updated[key] = val
        if key == anchor_key:
            updated["latest_game_version"] = version
            updated["latest_game_version_updated_at"] = timestamp
            inserted = True
    if not inserted:
        updated["latest_game_version"] = version
        updated["latest_game_version_updated_at"] = timestamp
    return updated


def sync_repository(repo_root: Path, *, check_only: bool) -> int:
    catalog, loaded_recipes, errors = validate_repository(repo_root)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        print(f"Validation failed with {len(errors)} error(s).", file=sys.stderr)
        return 1

    print(f"Validated {len(loaded_recipes)} recipe(s) in {repo_root / CATALOG_FILENAME}.")
    if check_only or catalog is None:
        return 0

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    changed = 0
    probe_errors = 0

    for idx, (entry, recipe_path, recipe_doc) in enumerate(loaded_recipes):
        rec_id = recipe_doc["id"]
        probe = recipe_doc.get("remote_version_probe")
        if probe is None and is_non_empty_str(recipe_doc.get("remote_version_url")):
            json_path = recipe_doc.get("remote_version_json_path")
            if is_non_empty_str(json_path):
                probe = {
                    "kind": "http_json",
                    "url": recipe_doc["remote_version_url"],
                    "json_path": json_path,
                }
        if not isinstance(probe, dict) or probe.get("kind") in ("none", "offline"):
            continue

        try:
            fetched = execute_remote_probe(probe, rec_id)
        except ProbeError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            probe_errors += 1
            continue

        if fetched is None:
            continue
        current = recipe_doc.get("latest_game_version")
        if fetched == current:
            print(f"UNCHANGED: {rec_id} ({fetched})")
            continue

        print(f"UPDATED: {rec_id} {current!r} -> {fetched!r}")
        new_recipe = set_version_fields(recipe_doc, "pack_version", fetched, now_utc)
        atomic_write_json(recipe_path, new_recipe)
        catalog["recipes"][idx] = set_version_fields(entry, "recipe_version", fetched, now_utc)
        changed += 1

    if changed > 0:
        atomic_write_json(repo_root / CATALOG_FILENAME, catalog)
        print(f"Synced {changed} recipe(s).")
    else:
        print("All remote probes up to date; no files modified.")

    return 1 if probe_errors > 0 else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and sync Imugi Instances game versions.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate catalog and recipe schemas without making network requests or writing files.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root containing instances_catalog.json (defaults to parent of scripts/).",
    )
    args = parser.parse_args(argv)
    return sync_repository(args.root.resolve(), check_only=args.check)


if __name__ == "__main__":
    sys.exit(main())
