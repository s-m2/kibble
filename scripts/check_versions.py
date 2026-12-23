"""Fail unless the engine, MCP package.json and MCP version.ts versions all match.

Python (kibble-engine) uses PEP 440 versioning (e.g. 1.0.0a0).
npm/TypeScript (@kibble-ai/mcp) uses semver (e.g. 1.0.0-alpha).

The lockstep check compares the base X.Y.Z version so the two schemes stay in
sync without requiring identical strings.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

root = Path(__file__).resolve().parent.parent

engine_meta = tomllib.loads((root / "engine" / "pyproject.toml").read_text())
engine_version = engine_meta["project"]["version"]

pkg_version = json.loads((root / "mcp" / "package.json").read_text())["version"]
version_ts = (root / "mcp" / "src" / "version.ts").read_text()
match = re.search(r'VERSION = "([^"]+)"', version_ts)
ts_version = match.group(1) if match else "<not found>"
eng_match = re.search(r'ENGINE_VERSION = "([^"]+)"', version_ts)
ts_engine_version = eng_match.group(1) if eng_match else "<not found>"


def _base_version(v: str) -> str:
    """Extract the X.Y.Z base version, dropping any prerelease suffix.

    PEP 440: 1.0.0a0, 1.0.0b1, 1.0.0rc2, 1.0.0
    semver:  1.0.0-alpha, 1.0.0-beta.1, 1.0.0-rc.2, 1.0.0
    All normalize to "1.0.0".
    """
    m = re.match(r"^(\d+\.\d+\.\d+)", v)
    if not m:
        return v
    return m.group(1)


versions = {
    "kibble-engine": engine_version,
    "mcp/package.json": pkg_version,
    "mcp/src/version.ts (VERSION)": ts_version,
    "mcp/src/version.ts (ENGINE_VERSION)": ts_engine_version,
}

if ts_version != pkg_version:
    sys.exit(f"mcp/src/version.ts VERSION ({ts_version}) != mcp/package.json ({pkg_version})")
if ts_engine_version != engine_version:
    sys.exit(
        f"mcp/src/version.ts ENGINE_VERSION ({ts_engine_version}) "
        f"!= engine/pyproject.toml ({engine_version})"
    )

base_versions = {_base_version(v) for v in versions.values()}
if len(base_versions) != 1:
    sys.exit(f"version mismatch: {versions}")
print(
    f"versions match: base {_base_version(engine_version)} "
    f"(engine={engine_version}, mcp={pkg_version})"
)
