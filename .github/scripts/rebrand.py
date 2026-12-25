#!/usr/bin/env python3
"""Rebrand Android app resources in source templates and the generated worktree."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

APP_NAME = "".join(map(chr, (0x1D676, 0x2013, 0x1D688, 0x1D682)))
ICON_URL = "https://i.postimg.cc/kXxckcR6/telegram.png"
DENSITIES = {
    "mdpi": (48, 108),
    "hdpi": (72, 162),
    "xhdpi": (96, 216),
    "xxhdpi": (144, 324),
    "xxxhdpi": (192, 432),
}
COLORS = {
    "#0088CC": "#00C853",
    "#3390EC": "#5EFC82",
    "#FF0088CC": "#FF00C853",
    "#FF3390EC": "#FF5EFC82",
}
COLOR_RE = re.compile(r"(?i)#(?:ff)?(?:0088cc|3390ec)\b")
ARGB_RE = re.compile(r"(?i)0xFF(?:0088CC|3390EC)\b")
STRING_RE = re.compile(r"(<string\b(?P<attrs>[^>]*)>)(?P<body>.*?)</string>", re.S)
NAME_RE = re.compile(r"""\bname\s*=\s*(["'])(.*?)\1""")
LABEL_RE = re.compile(r"""(\bandroid:label\s*=\s*)(["'])(.*?)(\2)""")
DRAWABLE_RE = re.compile(
    r"""<foreground\b[^>]*android:drawable=["']@drawable/([A-Za-z0-9_]+)["']"""
)
ADAPTIVE_REFERENCE_RE = re.compile(
    r"""android:drawable=["']@drawable/([A-Za-z0-9_]+)["']"""
)
SKIP = {".git", ".gradle", ".idea", ".kotlin", ".cxx", "build", "buildout", "node_modules"}
TEXT_SUFFIXES = {".xml", ".java", ".kt", ".kts", ".gradle", ".properties", ".cpp", ".h", ".hpp"}


def commands() -> tuple[list[str], list[str]]:
    magick = shutil.which("magick")
    if magick:
        return [magick], [magick, "identify"]
    convert, identify = shutil.which("convert"), shutil.which("identify")
    if convert and identify:
        return [convert], [identify]
    raise RuntimeError("ImageMagick is required: install magick or convert and identify")


def dimensions(path: Path, identify: list[str]) -> tuple[int, int]:
    result = subprocess.run(
        identify + ["-format", "%w %h", str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    width, height = map(int, result.stdout.split())
    if width < 1 or height < 1:
        raise RuntimeError(f"Invalid image dimensions: {path}")
    return width, height


def convert_icon(source: Path, target: Path, size: int, convert: list[str], identify: list[str]) -> bool:
    if target.is_symlink():
        raise RuntimeError(f"Refusing to overwrite symlinked icon: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=f".{target.stem}.", suffix=".png", dir=target.parent, delete=False
    ) as handle:
        temporary = Path(handle.name)
    try:
        subprocess.run(
            convert + [str(source), "-resize", f"{size}x{size}!", "-strip", str(temporary)],
            check=True,
            capture_output=True,
            text=True,
        )
        if dimensions(temporary, identify) != (size, size):
            raise RuntimeError(f"ImageMagick generated incorrect dimensions for {target}")
        if target.is_file() and target.read_bytes() == temporary.read_bytes():
            return False
        os.replace(temporary, target)
        return True
    finally:
        temporary.unlink(missing_ok=True)


def text_transform(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    updated = text
    if path.suffix.lower() == ".xml":
        if path.name == "AndroidManifest.xml" or (
            path.name == "strings.xml" or path.name.startswith("strings_")
        ):
            ET.fromstring(text)
        if path.name == "AndroidManifest.xml":
            def label(match: re.Match[str]) -> str:
                value = match.group(3)
                if value.startswith(("@", "?")):
                    return match.group(0)
                return f'{match.group(1)}{match.group(2)}{APP_NAME}{match.group(4)}'

            updated = LABEL_RE.sub(label, updated)
        if path.name == "strings.xml" or path.name.startswith("strings_"):
            def string_value(match: re.Match[str]) -> str:
                name_match = NAME_RE.search(match.group("attrs"))
                key = name_match.group(2) if name_match else ""
                body = match.group("body")
                if key.casefold() in {"appname", "app_name"}:
                    body = APP_NAME
                else:
                    body = re.sub(r"(?i)entinygram", APP_NAME, body)
                    if re.search(r"app|launcher|notification|channel", key, re.I):
                        body = re.sub(r"(?i)\bTelegram\b", APP_NAME, body)
                return match.group(1) + body + "</string>"

            updated = STRING_RE.sub(string_value, updated)
    updated = COLOR_RE.sub(lambda match: COLORS[match.group(0).upper()], updated)
    updated = ARGB_RE.sub(
        lambda match: ("0X" if match.group(0)[1] == "X" else "0x") + "FF00C853",
        updated,
    )
    if updated != text:
        path.write_text(updated, encoding="utf-8", newline="")
        return True
    return False


def walk_text(root: Path):
    if not root.is_dir():
        print(f"warning: missing source directory, skipping {root}", file=sys.stderr)
        return
    for current, dirs, names in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name not in SKIP]
        for name in names:
            path = Path(current, name)
            if path.suffix.lower() in TEXT_SUFFIXES:
                yield path


def resource_roots(repo: Path) -> list[Path]:
    result: list[Path] = []
    seen: set[Path] = set()
    for base in (
        repo / "src" / "res",
        repo / "worktree" / "TMessagesProj" / "src" / "main" / "res",
        repo / "worktree" / "TMessagesProj_App" / "src" / "main" / "res",
    ):
        if not base.is_dir():
            print(f"warning: missing Android resources, skipping {base}", file=sys.stderr)
            continue
        resolved = base.resolve()
        if resolved not in seen:
            result.append(base)
            seen.add(resolved)
    return result


def adaptive_foregrounds(res: Path) -> set[str]:
    result: set[str] = set()
    for path in res.glob("mipmap-anydpi-v26/*.xml"):
        root = ET.parse(path).getroot()
        if root.tag.endswith("adaptive-icon"):
            result.update(DRAWABLE_RE.findall(path.read_text(encoding="utf-8")))
    return result


def update_icons(repo: Path, source: Path, convert: list[str], identify: list[str]) -> int:
    changed = 0
    written: set[Path] = set()
    for res in resource_roots(repo):
        foregrounds = adaptive_foregrounds(res)
        existing_names = {
            path.stem
            for directory in res.iterdir()
            if directory.is_dir() and directory.name.startswith("mipmap-")
            for path in directory.iterdir()
        }
        if existing_names.intersection({"ic_launcher", "ic_launcher_round"}) or foregrounds:
            for density, (launcher_size, foreground_size) in DENSITIES.items():
                mipmap = res / f"mipmap-{density}"
                for name, size in (
                    ("ic_launcher", launcher_size),
                    ("ic_launcher_round", launcher_size),
                    ("ic_launcher_foreground", foreground_size),
                ):
                    target = mipmap / f"{name}.png"
                    if (mipmap / f"{name}.xml").exists():
                        continue
                    if target.resolve() not in written and convert_icon(
                        source, target, size, convert, identify
                    ):
                        changed += 1
                    written.add(target.resolve())
            for name in sorted(foregrounds):
                for density, (_, size) in DENSITIES.items():
                    target = res / f"drawable-{density}" / f"{name}.png"
                    if (target.parent / f"{name}.xml").exists():
                        continue
                    if target.resolve() not in written and convert_icon(
                        source, target, size, convert, identify
                    ):
                        changed += 1
                    written.add(target.resolve())

        for directory in res.iterdir():
            if not directory.is_dir() or not directory.name.startswith("mipmap-"):
                continue
            qualifier = directory.name.removeprefix("mipmap-")
            if qualifier in {"anydpi-v26", "anydpi", "nodpi"} or qualifier in DENSITIES:
                continue
            for name in ("ic_launcher", "ic_launcher_round", "ic_launcher_foreground"):
                target = directory / f"{name}.png"
                if target.is_file() and target.resolve() not in written:
                    size = dimensions(target, identify)[0]
                    if convert_icon(source, target, size, convert, identify):
                        changed += 1
                    written.add(target.resolve())

        for path in res.glob("mipmap-anydpi-v26/*.xml"):
            root = ET.parse(path).getroot()
            if not root.tag.endswith("adaptive-icon"):
                continue
            for name in ADAPTIVE_REFERENCE_RE.findall(path.read_text(encoding="utf-8")):
                if not any(
                    (directory / f"{name}.{ext}").is_file()
                    for directory in [res / "drawable", *res.glob("drawable-*")]
                    for ext in ("xml", "png", "webp", "jpg")
                ):
                    raise RuntimeError(f"{path} references missing adaptive drawable @{name}")
    return changed


def download_icon(identify: list[str]) -> tuple[Path, tempfile.TemporaryDirectory[str]]:
    if not ICON_URL.startswith("https://"):
        raise RuntimeError("Icon URL must use HTTPS")
    temporary = tempfile.TemporaryDirectory(prefix="gys-brand-")
    path = Path(temporary.name) / "telegram.png"
    try:
        request = urllib.request.Request(ICON_URL, headers={"User-Agent": "G-YS-branding/1.0"})
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError(f"Icon download returned HTTP {response.status}")
            path.write_bytes(response.read())
        dimensions(path, identify)
    except (OSError, RuntimeError, subprocess.CalledProcessError, ValueError):
        temporary.cleanup()
        raise
    return path, temporary


def main() -> int:
    repo = Path(__file__).resolve().parents[2]
    convert, identify = commands()
    source, temporary = download_icon(identify)
    try:
        changed = 0
        visited: set[Path] = set()
        for base in (repo / "src", repo / "worktree"):
            for path in walk_text(base):
                real_path = path.resolve()
                if real_path in visited:
                    continue
                visited.add(real_path)
                changed += text_transform(path)
        icon_count = update_icons(repo, source, convert, identify)
        print(f"Rebranding complete: {changed} text files, {icon_count} icon images")
    finally:
        temporary.cleanup()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError, ET.ParseError, ValueError) as error:
        print(f"rebrand: {error}", file=sys.stderr)
        raise SystemExit(1)
