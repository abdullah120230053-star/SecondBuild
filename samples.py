"""Deterministic heavy sample generators for performance testing."""

from __future__ import annotations

import json
import math
import os
import random
from pathlib import Path
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

_PALETTE = ("#1A1D24", "#1D4ED8", "#0F766E", "#B45309", "#9D174D")
_PREFIXES = (
    "alder", "amber", "ash", "birch", "bright", "brook", "cedar", "clear",
    "cloud", "cobalt", "copper", "crest", "dawn", "deep", "drift", "elder",
    "ember", "fern", "flint", "frost", "glade", "glen", "gold", "granite",
    "hazel", "iron", "jade", "larch", "lark", "linden", "maple", "meadow",
)
_SUFFIXES = (
    "arch", "bank", "beam", "bell", "bend", "bloom", "bound", "bridge",
    "brook", "cliff", "cove", "craft", "croft", "dale", "dell", "field",
    "ford", "forge", "gate", "grove", "haven", "heath", "hill", "hollow",
    "keep", "lane", "leaf", "mere", "mill", "moor", "peak", "stone",
)
_VOCABULARY = tuple(f"{p}{s}" for p in _PREFIXES for s in _SUFFIXES)


def _write_json(path: Path, data: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def generate_dense_notebook(out: Path, strokes: int = 2000) -> Path:
    """Create dense-notebook.json in `out` with `strokes` deterministic ink strokes."""
    if strokes < 0:
        raise ValueError("strokes must be non-negative.")

    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "dense-notebook.json"

    page_width = 1600
    page_height = 2200
    columns = 20
    points_per_stroke = 8

    items: list[dict] = []
    for index in range(strokes):
        col = index % columns
        row = index // columns
        origin_x = 60.0 + col * 74.0
        origin_y = 60.0 + (row % 50) * 40.0
        phase = index * 0.37
        points = []
        for step in range(points_per_stroke):
            t = step / (points_per_stroke - 1)
            x = round(origin_x + t * 56.0 + math.sin(phase + t * 3.14) * 6.0, 2)
            y = round(origin_y + math.cos(phase + t * 4.5) * 10.0 + t * 14.0, 2)
            pressure = round(0.35 + 0.55 * abs(math.sin(phase + step * 0.5)), 3)
            points.append({"x": x, "y": y, "pressure": pressure})
        items.append(
            {
                "id": f"stroke-{index:05d}",
                "tool": "pen",
                "color": _PALETTE[index % len(_PALETTE)],
                "width": round(1.5 + (index % 5) * 0.5, 2),
                "page": index // 1000,
                "points": points,
            }
        )

    payload = {
        "version": 1,
        "title": "Dense Benchmark Notebook",
        "generator": "secondbuild.samples",
        "page_width": page_width,
        "page_height": page_height,
        "stroke_count": strokes,
        "strokes": items,
    }
    _write_json(target, payload)
    return target


def _chapter_xhtml(chapter_number: int, paragraphs: int = 360) -> str:
    rng = random.Random(chapter_number)
    vocab = _VOCABULARY
    vocab_len = len(vocab)
    body_parts = [f"<h1>Chapter {chapter_number}</h1>"]
    for para_idx in range(1, paragraphs + 1):
        words = [vocab[rng.randrange(vocab_len)] for _ in range(28)]
        sentence = " ".join(words).capitalize() + "."
        body_parts.append(
            f'<p id="c{chapter_number}-p{para_idx}">{escape(sentence)}</p>'
        )
    body = "\n      ".join(body_parts)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE html>\n"
        '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">\n'
        "  <head>\n"
        f"    <title>Chapter {chapter_number}</title>\n"
        "  </head>\n"
        "  <body>\n"
        f"      {body}\n"
        "  </body>\n"
        "</html>\n"
    )


def _nav_xhtml(chapter_files: list[tuple[int, str]]) -> str:
    items = "\n          ".join(
        f'<li><a href="{filename}">Chapter {num}</a></li>'
        for num, filename in chapter_files
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<!DOCTYPE html>\n"
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="en">\n'
        "  <head>\n"
        "    <title>Table of Contents</title>\n"
        "  </head>\n"
        "  <body>\n"
        '    <nav epub:type="toc" id="toc">\n'
        "      <h1>Contents</h1>\n"
        "      <ol>\n"
        f"          {items}\n"
        "      </ol>\n"
        "    </nav>\n"
        "  </body>\n"
        "</html>\n"
    )


def _content_opf(chapter_files: list[tuple[int, str]]) -> str:
    manifest_items = "\n    ".join(
        f'<item id="ch{num:03d}" href="{filename}" media-type="application/xhtml+xml"/>'
        for num, filename in chapter_files
    )
    spine_items = "\n    ".join(
        f'<itemref idref="ch{num:03d}"/>' for num, _ in chapter_files
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        '    <dc:identifier id="bookid">urn:uuid:00000000-0000-4000-8000-000000000001</dc:identifier>\n'
        "    <dc:title>Large Sample EPUB</dc:title>\n"
        "    <dc:language>en</dc:language>\n"
        '    <meta property="dcterms:modified">2026-01-01T00:00:00Z</meta>\n'
        "  </metadata>\n"
        "  <manifest>\n"
        '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>\n'
        f"    {manifest_items}\n"
        "  </manifest>\n"
        "  <spine>\n"
        f"    {spine_items}\n"
        "  </spine>\n"
        "</package>\n"
    )


def generate_large_epub(out: Path, target_kb: int = 1024) -> Path:
    """Create a valid EPUB ZIP at `out / 'large-sample.epub'` >= `target_kb` KB."""
    if target_kb < 1:
        raise ValueError("target_kb must be at least 1.")

    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "large-sample.epub"
    target_bytes = target_kb * 1024

    container_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        "  <rootfiles>\n"
        '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
        "  </rootfiles>\n"
        "</container>\n"
    )

    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("mimetype", b"application/epub+zip", compress_type=ZIP_STORED)
        archive.writestr("META-INF/container.xml", container_xml)

        chapter_files: list[tuple[int, str]] = []
        chapter_number = 1
        while True:
            filename = f"chapter-{chapter_number:03d}.xhtml"
            archive.writestr(f"OEBPS/{filename}", _chapter_xhtml(chapter_number))
            chapter_files.append((chapter_number, filename))
            written = archive.fp.tell() if archive.fp is not None else 0
            if written >= target_bytes:
                break
            chapter_number += 1

        archive.writestr("OEBPS/nav.xhtml", _nav_xhtml(chapter_files))
        archive.writestr("OEBPS/content.opf", _content_opf(chapter_files))

    os.replace(temporary, target)
    return target
