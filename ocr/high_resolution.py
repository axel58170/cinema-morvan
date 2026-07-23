from __future__ import annotations

from dataclasses import replace
from io import BytesIO
import importlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unicodedata
from typing import Any, Callable, Dict, Iterable, List, Mapping, Sequence, Set, Tuple

from parsing.screenings import Screening


def _normalized_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value or "")
    normalized = "".join(
        character for character in normalized
        if not unicodedata.combining(character)
    )
    normalized = re.sub(r"[^a-z0-9]+", " ", normalized.lower())
    return re.sub(r"\s+", " ", normalized).strip()


def locate_title_pages(
    page_texts: Sequence[str],
    titles: Iterable[str],
) -> List[int]:
    normalized_titles = {
        normalized
        for title in titles
        if (normalized := _normalized_text(title))
    }
    pages: Set[int] = set()
    for page_index, page_text in enumerate(page_texts):
        normalized_page = _normalized_text(page_text)
        if any(title in normalized_page for title in normalized_titles):
            pages.add(page_index)
    return sorted(pages)


def screening_alignment_key(
    screening: Screening,
) -> Tuple[str, str, str, str | None]:
    return (
        screening.cinema,
        screening.date,
        screening.time,
        screening.version,
    )


def reconcile_unresolved_titles(
    primary: Sequence[Screening],
    fallback: Sequence[Screening],
    lookup_status_by_title: Mapping[str, str],
    lookup_tmdb: Callable[[str], Mapping[str, Any]],
) -> List[Screening]:
    fallback_by_key = {
        screening_alignment_key(screening): screening
        for screening in fallback
    }
    lookup_cache: Dict[str, Mapping[str, Any]] = {}
    reconciled: List[Screening] = []
    for screening in primary:
        if lookup_status_by_title.get(screening.movie_title) not in {
            "not_found",
            "error",
        }:
            reconciled.append(screening)
            continue
        candidate = fallback_by_key.get(screening_alignment_key(screening))
        if not candidate or candidate.movie_title == screening.movie_title:
            reconciled.append(screening)
            continue
        if candidate.movie_title not in lookup_cache:
            lookup_cache[candidate.movie_title] = lookup_tmdb(candidate.movie_title)
        identity = lookup_cache[candidate.movie_title]
        if (
            identity.get("tmdb_lookup_status") == "matched"
            and identity.get("tmdb_id")
        ):
            reconciled.append(replace(screening, movie_title=candidate.movie_title))
        else:
            reconciled.append(screening)
    return reconciled


def _render_with_pdfium(
    pdf_path: str,
    page_indices: Iterable[int],
    *,
    dpi: int,
) -> Dict[int, bytes]:
    pdfium = importlib.import_module("pypdfium2")

    document = pdfium.PdfDocument(pdf_path)
    rendered: Dict[int, bytes] = {}
    try:
        for page_index in sorted(set(page_indices)):
            page = document[page_index]
            bitmap = page.render(scale=dpi / 72)
            image = bitmap.to_pil()
            output = BytesIO()
            image.save(output, format="PNG")
            rendered[page_index] = output.getvalue()
            bitmap.close()
            page.close()
    finally:
        document.close()
    return rendered


def _render_with_pdftoppm(
    pdf_path: str,
    page_indices: Iterable[int],
    *,
    dpi: int,
) -> Dict[int, bytes]:
    executable = shutil.which("pdftoppm")
    if not executable:
        raise RuntimeError("pdftoppm is not installed")
    rendered: Dict[int, bytes] = {}
    with tempfile.TemporaryDirectory(prefix="cinema-ocr-") as directory:
        temp_dir = Path(directory)
        for page_index in sorted(set(page_indices)):
            page_number = page_index + 1
            output_prefix = temp_dir / f"page-{page_number}"
            subprocess.run(
                [
                    executable,
                    "-f", str(page_number),
                    "-l", str(page_number),
                    "-r", str(dpi),
                    "-png",
                    "-singlefile",
                    pdf_path,
                    str(output_prefix),
                ],
                check=True,
                capture_output=True,
            )
            rendered[page_index] = output_prefix.with_suffix(".png").read_bytes()
    return rendered


def render_pdf_pages(
    pdf_path: str,
    page_indices: Iterable[int],
    *,
    dpi: int = 300,
) -> Dict[int, bytes]:
    requested_pages = sorted(set(page_indices))
    try:
        return _render_with_pdfium(pdf_path, requested_pages, dpi=dpi)
    except (ImportError, ModuleNotFoundError):
        try:
            return _render_with_pdftoppm(pdf_path, requested_pages, dpi=dpi)
        except Exception as error:
            raise RuntimeError(
                "No PDF rendering backend is available: "
                "pypdfium2 could not be imported and pdftoppm failed"
            ) from error
