#!/usr/bin/env python3
"""Rebrand Android resources in the prepared entinyGram workspace."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

APP_NAME = chr(0x1D676) + chr(0x2013) + chr(0x1D688) + chr(0x1D682)
ICON_URL = "https://i.postimg.cc/kXxckcR6/telegram.png"
DENSITIES = {
    "mdpi": (48, 108),
    "hdpi": (72, 162),
    "xhdpi": (96, 216),
    "xxhdpi": (144, 324),
    "xxxhdpi": (192, 432),
}
TEXT_EXTENSIONS = {
    ".gradle",
    ".java",
    ".json",
    ".kt",
    ".kts",
    ".properties",
    ".rs",
    ".svg",
    ".xml",
}
SKIP_DIRS = {
    ".git",
    ".gradle",
    ".idea",
    ".kotlin",
    ".cxx",
    "build",
    "buildout",
    "node_modules",
}
COLOR_REPLACEMENTS = {
    "#0088CC": "#00C853",
    "#FF0088CC": "#FF00C853",
    "#3390EC": "#00C853",
    "#FF3390EC": "#FF00C853",
    "#FFF20C3C": "#FF00C853",
    "#FFA00320": "#FF00A344",
    "#6750A4": "#00C853",
    "#FF7B61FF": "#FF00A344",
    "#FF5B8CFF": "#FF5EFC82",
}
COLOR_LITERAL = re.compile(
    r"(?i)#(?:0088cc|ff0088cc|3390ec|ff3390ec|fff20c3c|ffa00320|6750a4|ff7b61ff|ff5b8cff)\b"
)
ARGB_LITERAL = re.compile(r"(?i)0x(?:ff0088cc|ff3390ec)\b")
STRING_ELEMENT = re.compile(
    r"(?P<open><string\b(?P<attrs>[^>]*)>)(?P<body>.*?)</string>",
    re.DOTALL,
)
ATTRIBUTE_NAME = re.compile(r"""\bname\s*=\s*(?P<quote>["'])(?P<name>.*?)(?P=quote)""")
MANIFEST_LABEL = re.compile(
    r"""(?P<prefix>\bandroid:label\s*=\s*)(?P<quote>["'])(?P<value>.*?)(?P=quote)"""
)
ADAPTIVE_FOREGROUND = re.compile(
    r"""<foreground\b[^>]*\bandroid:drawable\s*=\s*["']@(?P<kind>drawable|mipmap)/(?P<name>[A-Za-z0-9_]+)["']"""
)
ADAPTIVE_DRAWABLE = re.compile(
    r"""android:drawable\s*=\s*["']@(?P<kind>drawable|mipmap)/(?P<name>[A-Za-z0-9_]+)["']"""
)


def image_magick() -> tuple[list[str], list[str]]:
    magick = shutil.which("magick")
    if magick:
        return [magick], [magick, "identify"]
    convert = shutil.which("convert")
    identify = shutil.which("identify")
    if convert and identify:
        return [convert], [identify]
    raise RuntimeError("ImageMagick is required (install magick or convert and identify)")


def identify(image: Path, identify_command: list[str]) -> tuple[int, int]:
    result = subprocess.run(
        identify_command + ["-format", "%w %h", str(image)],
        check=True,
        capture_output=True,
        text=True,
    )
    try:
        width, height = (int(value) for value in result.stdout.split())
    except (ValueError, TypeError) as error:
        raise RuntimeError(f"ImageMagick could not read image dimensions: {image}") from error
    if width <= 0 or height <= 0:
        raise RuntimeError(f"Image has invalid dimensions: {image}")
    return width, height


def write_image(
    source: Path,
    destination: Path,
    size: tuple[int, int],
    convert_command: list[str],
    identify_command: list[str],
    repository: Path,
) -> bool:
    target = destination.resolve() if destination.is_symlink() else destination
    if not target.resolve().is_relative_to(repository.resolve()):
        raise RuntimeError(f"Refusing to write outside repository: {destination}")
    width, height = size
    if target.exists() and target.suffix.lower() != ".png":
        raise RuntimeError(f"Refusing to replace non-PNG resource: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=f".{target.stem}.", suffix=".png", dir=target.parent, delete=False
    ) as temporary:
        temp_path = Path(temporary.name)
    try:
        subprocess.run(
            convert_command
            + [
                str(source),
                "-resize",
                f"{width}x{height}!",
                "-strip",
                str(temp_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        if identify(temp_path, identify_command) != size:
            raise RuntimeError(f"ImageMagick produced the wrong size for {destination}")
        if target.is_file() and target.read_bytes() == temp_path.read_bytes():
            return False
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)
    return True


def update_strings(text: str) -> str:
    def replace_string(match: re.Match[str]) -> str:
        attrs = match.group("attrs")
        name_match = ATTRIBUTE_NAME.search(attrs)
        name = name_match.group("name") if name_match else ""
        body = match.group("body")
        if name.casefold() in {"app_name", "appname"}:
            body = APP_NAME
        else:
            body = re.sub(r"(?i)entinygram", APP_NAME, body)
            if re.search(r"notification.*channel|channel.*notification", name, re.I):
                body = re.sub(r"(?i)\bTelegram\b", APP_NAME, body)
        return match.group("open") + body + "</string>"

    return STRING_ELEMENT.sub(replace_string, text)


def update_manifest(text: str) -> str:
    def replace_label(match: re.Match[str]) -> str:
        value = match.group("value")
        if value.startswith(("@", "?")):
            return match.group(0)
        return f'{match.group("prefix")}{match.group("quote")}{APP_NAME}{match.group("quote")}'

    return MANIFEST_LABEL.sub(replace_label, text)


def update_colors(text: str) -> str:
    def replace_hex(match: re.Match[str]) -> str:
        return COLOR_REPLACEMENTS[match.group(0).upper()]

    def replace_argb(match: re.Match[str]) -> str:
        value = "0xff00c853"
        return value.upper() if match.group(0).isupper() else value

    return ARGB_LITERAL.sub(replace_argb, COLOR_LITERAL.sub(replace_hex, text))


def transform_text_file(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    updated = update_colors(text)
    if path.name == "AndroidManifest.xml":
        updated = update_manifest(updated)
    if path.suffix.lower() == ".xml" and (
        path.name == "strings.xml" or path.name.startswith("strings_")
    ):
        updated = update_strings(updated)
    if updated == text:
        return False
    path.write_text(updated, encoding="utf-8", newline="")
    return True


def text_files(roots: list[Path]):
    visited: set[Path] = set()
    for root in roots:
        if not root.is_dir():
            print(f"warning: source directory not found; skipping {root}", file=sys.stderr)
            continue
        for current, directories, filenames in os.walk(root, followlinks=False):
            directories[:] = sorted(name for name in directories if name not in SKIP_DIRS)
            for filename in filenames:
                path = Path(current, filename)
                if path.suffix.lower() not in TEXT_EXTENSIONS:
                    continue
                resolved = path.resolve()
                if resolved in visited:
                    continue
                visited.add(resolved)
                yield path


def resource_roots(repository: Path) -> list[Path]:
    candidates = [
        repository / "src" / "res",
        repository / "worktree" / "TMessagesProj" / "src" / "main" / "res",
        repository / "worktree" / "TMessagesProj_App" / "src" / "main" / "res",
    ]
    roots: list[Path] = []
    seen: set[Path] = set()
    for candidate in candidates:
        if not candidate.is_dir():
            print(f"warning: resource directory not found; skipping {candidate}", file=sys.stderr)
            continue
        resolved = candidate.resolve()
        if resolved not in seen:
            seen.add(resolved)
            roots.append(candidate)
    return roots


def resource_files(root: Path):
    for child in root.iterdir():
        if child.is_dir() and (
            child.name == "mipmap" or child.name.startswith("mipmap-")
            or child.name == "drawable" or child.name.startswith("drawable-")
        ):
            for path in child.iterdir():
                if path.is_file() and not path.is_symlink():
                    yield child, path
                elif path.is_symlink() and path.resolve().is_file():
                    yield child, path


def adaptive_names(root: Path) -> set[str]:
    foregrounds: set[str] = set()
    for directory in root.glob("mipmap-anydpi-v26"):
        for path in directory.glob("*.xml"):
            text = path.read_text(encoding="utf-8")
            if "<adaptive-icon" not in text:
                continue
            foregrounds.update(
                match.group("name")
                for match in ADAPTIVE_FOREGROUND.finditer(text)
                if match.group("kind") == "drawable"
            )
    return foregrounds


def validate_adaptive_references(root: Path) -> None:
    for directory in root.glob("mipmap-anydpi-v26"):
        for path in directory.glob("*.xml"):
            text = path.read_text(encoding="utf-8")
            if "<adaptive-icon" not in text:
                continue
            for match in ADAPTIVE_DRAWABLE.finditer(text):
                if match.group("kind") != "drawable":
                    continue
                name = match.group("name")
                if not any(
                    (directory / f"{name}.{extension}").is_file()
                    for directory in [root / "drawable", *root.glob("drawable-*")]
                    for extension in ("xml", "png", "webp", "jpg")
                ):
                    raise RuntimeError(
                        f"Adaptive icon {path} references missing drawable @{name}"
                    )


def update_icons(
    repository: Path,
    source: Path,
    identify_command: list[str],
    convert_command: list[str],
) -> int:
    changed = 0
    generated: set[Path] = set()
    for root in resource_roots(repository):
        files = list(resource_files(root))
        stems = {path.stem for _, path in files}
        foregrounds = adaptive_names(root)
        launcher_present = bool({"ic_launcher", "ic_launcher_round"} & stems)
        if launcher_present:
            for density, (legacy_size, _) in DENSITIES.items():
                directory = root / f"mipmap-{density}"
                for name in ("ic_launcher", "ic_launcher_round"):
                    destination = directory / f"{name}.png"
                    if destination.resolve() in generated:
                        continue
                    if (directory / f"{name}.xml").exists():
                        continue
                    if write_image(
                        source,
                        destination,
                        (legacy_size, legacy_size),
                        convert_command,
                        identify_command,
                        repository,
                    ):
                        changed += 1
                    generated.add(destination.resolve())

        for name in sorted(foregrounds):
            for density, (_, foreground_size) in DENSITIES.items():
                destination = root / f"drawable-{density}" / f"{name}.png"
                if destination.resolve() in generated:
                    continue
                density_directory = destination.parent
                if (density_directory / f"{name}.xml").exists():
                    continue
                if write_image(
                    source,
                    destination,
                    (foreground_size, foreground_size),
                    convert_command,
                    identify_command,
                    repository,
                ):
                    changed += 1
                generated.add(destination.resolve())

        for directory, path in files:
            if path.suffix.lower() not in {".png", ".webp", ".jpg", ".jpeg"}:
                continue
            if path.stem not in {"ic_launcher", "ic_launcher_round"}:
                continue
            qualifier = directory.name.partition("-")[2]
            if qualifier in DENSITIES:
                continue
            target = path.resolve() if path.is_symlink() else path
            if target.resolve() in generated:
                continue
            dimensions = identify(target, identify_command)
            if write_image(
                source, path, dimensions, convert_command, identify_command, repository
            ):
                changed += 1
            generated.add(target.resolve())

        validate_adaptive_references(root)
    return changed


def load_image(
    image_arg: str | None, identify_command: list[str]
) -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    if image_arg:
        image = Path(image_arg).expanduser().resolve()
        if not image.is_file():
            raise RuntimeError(f"Icon image does not exist: {image}")
        identify(image, identify_command)
        return image, None
    if not ICON_URL.startswith("https://"):
        raise RuntimeError("Icon source must use HTTPS")
    temporary = tempfile.TemporaryDirectory(prefix="gys-brand-")
    image = Path(temporary.name) / "telegram.png"
    request = urllib.request.Request(
        ICON_URL, headers={"User-Agent": "G-YS-branding/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError(f"Icon download failed with HTTP {response.status}")
            image.write_bytes(response.read())
        identify(image, identify_command)
    except (OSError, RuntimeError, subprocess.CalledProcessError):
        temporary.cleanup()
        raise
    return image, temporary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--image", help="use a local image instead of downloading the configured icon")
    args = parser.parse_args()
    repository = args.root.expanduser().resolve()
    if not repository.is_dir():
        parser.error(f"repository root is not a directory: {repository}")

    convert_command, identify_command = image_magick()
    image, temporary = load_image(args.image, identify_command)
    try:
        changed_files = 0
        roots = [repository / "src", repository / "worktree"]
        for path in text_files(roots):
            if transform_text_file(path):
                changed_files += 1
                print(f"updated {path.relative_to(repository)}")
        changed_icons = update_icons(repository, image, identify_command, convert_command)
        print(
            f"rebranding complete: {changed_files} text file(s), "
            f"{changed_icons} icon image(s); app name is {APP_NAME}"
        )
    finally:
        if temporary is not None:
            temporary.cleanup()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"rebrand: {error}", file=sys.stderr)
        raise SystemExit(1)
