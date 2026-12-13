"""The guidelines' images: logos and icons a page spec names, as it names a layout.

``images.search_path`` lists folders (relative to the guidelines file declaring them). A spec's
``image: logo`` (an image) or ``icon: logo`` (a button) is ``logo.svg`` or ``logo.png`` in the
first folder that has it. SVG and PNG are the formats probe 59 stored (alike: the file, byte for
byte, in ``StaticResources/RegisteredResources``); nothing else is accepted.

The stored copy is named from the image's name (:func:`stored_name`), the way Desktop names its
copies (``icon2888382142243149.png``, probe 59) but derived rather than drawn, so every visual
naming one image shares one copy, a re-run is a no-op, and an edited source file rewrites the
copy in place.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from blueprint.pbir import ids

EXTENSIONS = (".svg", ".png")


class ImageError(Exception):
    pass


@dataclass(frozen=True)
class Image:
    name: str  # as the spec names it
    path: Path  # the file in the search path

    @property
    def file_name(self) -> str:
        """What Desktop records as the image's name: the original file name (probe 59)."""
        return self.path.name

    @property
    def stored_name(self) -> str:
        return stored_name(self.name, self.path.suffix)


def stored_name(name: str, suffix: str) -> str:
    """``<name><16 digits><suffix>``: Desktop's form for a stored image, digits derived from the
    name and the format."""
    digits = str(int(ids.derive("image", name, suffix), 16))[:16]
    return f"{name}{digits}{suffix}"


def available(search_path: tuple[Path, ...]) -> list[str]:
    """Every image name the search path offers, in name order (a missing folder offers none)."""
    names: set[str] = set()
    for folder in search_path:
        if folder.is_dir():
            names |= {p.stem for p in folder.iterdir() if p.suffix in EXTENSIONS and p.is_file()}
    return sorted(names)


def find(name: str, search_path: tuple[Path, ...]) -> Image:
    """``name`` as a file: the first folder on the search path holding ``name.svg`` or
    ``name.png``. Refused if no folder holds it, or the first one holds both."""
    for folder in search_path:
        hits = [folder / f"{name}{ext}" for ext in EXTENSIONS if (folder / f"{name}{ext}").is_file()]
        if len(hits) > 1:
            raise ImageError(f"image {name!r}: {folder} holds both {name}.svg and {name}.png; keep one")
        if hits:
            return Image(name, hits[0])
    if not search_path:
        raise ImageError(f"image {name!r}: the guidelines set no images.search_path (folders of "
                         "<name>.svg or <name>.png)")
    offered = available(search_path)
    raise ImageError(f"image {name!r}: no {name}.svg or {name}.png in images.search_path "
                     f"({', '.join(str(p) for p in search_path)}); "
                     + (f"available: {', '.join(offered)}" if offered else "it holds no images"))
