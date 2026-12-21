"""License texts for the About screen: SubGen's own license and the notices of the third-party code it ships.

Everything is read from files on this server, so the screens work offline. Python packages are read from their
installed metadata, so the list always matches what this install actually contains.
"""

from __future__ import annotations

import re
from functools import lru_cache
from importlib import metadata
from pathlib import Path

STATIC = Path(__file__).resolve().parent / "static"
LICENSE_FILE = STATIC / "legal" / "LICENSE.txt"
FONT_NOTICES = (
    ("Atkinson Hyperlegible Next", "OFL-1.1", STATIC / "fonts" / "OFL-AtkinsonHyperlegibleNext.txt"),
    ("Atkinson Hyperlegible Mono", "OFL-1.1", STATIC / "fonts" / "OFL-AtkinsonHyperlegibleMono.txt"),
)
# Files a package ships its license or notice in (anywhere in its dist-info, or a licenses/ folder in it).
_NOTICE_NAME = re.compile(r"(^|/)(licen[cs]e|copying|notice|authors)[^/]*$", re.IGNORECASE)
_MAX_TEXT = 2_000_000  # one package's texts; torch's notice file is the largest at about 0.5 MB
OWN_DIST = "subgen"


def own_license() -> str:
    return LICENSE_FILE.read_text(encoding="utf-8")


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _license_name(dist: metadata.Distribution) -> str:
    meta = dist.metadata
    expression = (meta.get("License-Expression") or "").strip()
    if expression:
        return expression
    classifiers = [c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License ::")]
    classifiers = [c for c in classifiers if c and c != "OSI Approved"]
    if classifiers:
        return ", ".join(dict.fromkeys(classifiers))
    text = (meta.get("License") or "").strip()
    # Some packages put the whole license text in this field: keep only a short name.
    if text and "\n" not in text and len(text) <= 60:
        return text
    return "See the license text"


@lru_cache(maxsize=1)
def _distributions() -> dict[str, metadata.Distribution]:
    found: dict[str, metadata.Distribution] = {}
    for dist in metadata.distributions():
        name = dist.metadata.get("Name")
        if not name or _normalize(name) == OWN_DIST:
            continue
        found.setdefault(_normalize(name), dist)
    return found


def third_party() -> dict[str, list[dict[str, str]]]:
    """Bundled fonts and installed Python packages, sorted by name."""
    fonts = [{"name": name, "license": spdx, "url": f"/static/fonts/{path.name}"} for name, spdx, path in FONT_NOTICES]
    packages = [
        {"id": key, "name": dist.metadata["Name"], "version": dist.version or "", "license": _license_name(dist)}
        for key, dist in _distributions().items()
    ]
    packages.sort(key=lambda p: p["name"].lower())
    return {"fonts": fonts, "packages": packages}


def package_text(package_id: str) -> str | None:
    """The license and notice files one installed package ships, or None if there is no such package."""
    dist = _distributions().get(_normalize(package_id))
    if dist is None:
        return None
    parts: list[str] = []
    size = 0
    for file in sorted(dist.files or [], key=str):
        path = str(file)
        if ".dist-info/" not in path or not _NOTICE_NAME.search(path):
            continue
        try:
            text = Path(dist.locate_file(file)).read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not text:
            continue
        if size + len(text) > _MAX_TEXT:
            parts.append(f"(More notice files in {path.split('/', 1)[0]} were left out here.)")
            break
        parts.append(f"{Path(path).name}\n\n{text}")
        size += len(text)
    if not parts:
        meta_text = (dist.metadata.get("License") or "").strip()
        if meta_text:
            parts.append(meta_text)
    return "\n\n\n".join(parts) if parts else ""
