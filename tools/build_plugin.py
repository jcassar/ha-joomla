"""Builds the Joomla plugin's installable zip: dist/plg_system_homeassistant-<version>.zip.

    python tools/build_plugin.py

The version is the one in the plugin's manifest (homeassistant.xml); it must match the class's VERSION constant.
Install the zip in Joomla under System > Install > Extensions.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "joomla" / "plg_system_homeassistant"
DIST = ROOT / "dist"
# A fixed date for every entry, so the same sources always make the same zip.
STAMP = (2026, 1, 1, 0, 0, 0)


def version() -> str:
    manifest = (PLUGIN / "homeassistant.xml").read_text(encoding="utf-8")
    found = re.search(r"<version>([^<]+)</version>", manifest)
    if not found:
        sys.exit("no <version> in homeassistant.xml")
    ver = found.group(1).strip()
    php = (PLUGIN / "src" / "Extension" / "HomeAssistant.php").read_text(encoding="utf-8")
    if f"public const VERSION = '{ver}';" not in php:
        sys.exit(f"HomeAssistant::VERSION does not match the manifest's {ver}")
    return ver


def build() -> Path:
    ver = version()
    DIST.mkdir(exist_ok=True)
    out = DIST / f"plg_system_homeassistant-{ver}.zip"
    files = sorted(p for p in PLUGIN.rglob("*") if p.is_file())
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(PLUGIN).as_posix(), STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
    return out


if __name__ == "__main__":
    print(build())
