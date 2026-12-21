"""Host-side source bundle manifests (SPEC §4.35)."""

from hashlib import sha256

import cardinal


def _header(name, versions):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("invalid-manifest: expected a distribution name")
    if not isinstance(versions, dict):
        raise ValueError("invalid-version-range: expected min and max")
    bounds = []
    for key in ("min", "max"):
        pair = versions.get(key)
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                or any(type(n) is not int or n < 0 for n in pair)):
            raise ValueError(f"invalid-version-range: invalid {key}")
        bounds.append(tuple(pair))
    low, high = bounds
    if low[0] != high[0] or low > high:
        raise ValueError("invalid-version-range: expected ordered bounds within one major")
    return low, high


def _digest(name, source):
    if not isinstance(name, str) or not name or not isinstance(source, str):
        raise ValueError("invalid-module: expected module name and source string")
    try:
        return sha256(source.encode("utf-8")).hexdigest()
    except UnicodeEncodeError as exc:
        raise ValueError(f"invalid-module: {name}: invalid UTF-8 source") from exc


def _exports(name, source):
    try:
        statements = cardinal.Parser(source).parse()
    except cardinal.ProgramError as exc:
        raise ValueError(f"invalid-module: {name}: {exc}") from exc
    return sorted({stmt.args[0] for stmt in statements if stmt.exported})


def build_manifest(name, modules, min_version=None, max_version=None):
    """Build JSON-compatible metadata. Omitted bounds default to the runtime."""
    versions = {"min": cardinal.LANGUAGE_VERSION if min_version is None else min_version,
                "max": cardinal.LANGUAGE_VERSION if max_version is None else max_version}
    low, high = _header(name, versions)
    if not isinstance(modules, dict):
        raise ValueError("invalid-module: expected a modules dictionary")
    entries = {key: {"sha256": _digest(key, src), "exports": _exports(key, src)}
               for key, src in modules.items()}
    return {"name": name, "language_version": {"min": list(low), "max": list(high)},
            "modules": entries}


def verify_manifest(manifest, modules):
    """Validate the bundle before passing modules to Cardinal. Raise on failure."""
    if not isinstance(manifest, dict):
        raise ValueError("invalid-manifest: expected a dictionary")
    low, high = _header(manifest.get("name"), manifest.get("language_version"))
    if not low <= cardinal.LANGUAGE_VERSION <= high:
        raise ValueError(f"incompatible-version: runtime {cardinal.language_version()}")
    entries = manifest.get("modules")
    if not isinstance(entries, dict) or not isinstance(modules, dict):
        raise ValueError("invalid-manifest: expected module dictionaries")
    if entries.keys() != modules.keys():
        raise ValueError("module-mismatch: bundle and manifest module names differ")
    for name, source in modules.items():
        entry = entries[name]
        if not isinstance(entry, dict):
            raise ValueError(f"invalid-manifest: invalid entry for {name}")
        if _digest(name, source) != entry.get("sha256"):
            raise ValueError(f"hash-mismatch: {name}")
        if _exports(name, source) != entry.get("exports"):
            raise ValueError(f"export-mismatch: {name}")
