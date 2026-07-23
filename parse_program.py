#!/usr/bin/env python3
"""
Lossless cinema schedule extractor using Mistral OCR.

Pipeline:
1) Send PDF to Mistral OCR API.
2) Parse OCR markdown into tables/rows.
3) Resolve dates from week headers + day columns.
4) Expand each time cell into individual screening objects.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from dataclasses import replace
from typing import Any, Dict, List, Optional, Tuple
from api_clients import call_mistral_image_ocr, fetch_tmdb_details
from ocr.high_resolution import (
    locate_title_pages,
    reconcile_unresolved_titles,
    render_pdf_pages,
)
from ocr.mistral import collect_page_texts, extract_raw_texts
from parsing.screenings import (
    DEFAULT_YEAR,
    infer_programme_year,
    parse_screenings,
    Screening,
    screenings_to_records,
)
from rules.rules import Rules, ScreeningRecord, apply_rules, load_rules
from movies.blurbs import build_movies_from_texts
from typography import normalize_french_typography

PDF_PATH = "INTERNET-MORVAN.pdf"  # adjust if needed

# ---- OCR ----


def normalize_texts(texts: List[str]) -> List[str]:
    return [normalize_french_typography(text) for text in texts]

def records_to_dicts(records: List[ScreeningRecord], include_tmdb: bool) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    for r in records:
        item = {
            "cinema": r.cinema,
            "movie_title": r.movie_title,
            "date": r.date,
            "time": r.time,
            "version": r.version,
        }
        if include_tmdb:
            item["original_title"] = r.original_title
            item["original_language"] = r.original_language
            item["yt_trailer_url"] = r.yt_trailer_url
        output.append(item)
    return output


# ---- Main ----

def build_screenings_from_texts(
    texts: List[str],
    tmdb_key: str,
    rules: Rules,
) -> List[Dict[str, Any]]:
    screenings = parse_screenings(texts)
    return build_screenings(screenings, tmdb_key, rules)


def build_screenings(
    screenings: List[Screening],
    tmdb_key: str,
    rules: Rules,
) -> List[Dict[str, Any]]:
    records = screenings_to_records(screenings)

    if not tmdb_key:
        records = apply_rules(records, rules)
        return records_to_dicts(records, include_tmdb=False)

    info_cache: Dict[str, Dict[str, Optional[str]]] = {}
    enriched: List[ScreeningRecord] = []
    for record in records:
        title = record.movie_title or ""
        if title not in info_cache:
            info_cache[title] = fetch_tmdb_details(title, tmdb_key)
        info = info_cache[title]
        enriched.append(
            replace(
                record,
                original_title=info.get("original_title"),
                original_language=info.get("original_language"),
                yt_trailer_url=info.get("yt_trailer_url"),
            )
        )

    enriched = apply_rules(enriched, rules)
    return records_to_dicts(enriched, include_tmdb=True)


def apply_high_resolution_title_fallback(
    pdf_path: str,
    primary_texts: List[str],
    primary_screenings: List[Screening],
    primary_movies: List[Dict[str, Any]],
    tmdb_key: str,
) -> List[Screening]:
    if not tmdb_key:
        return primary_screenings
    statuses = {
        movie["movie_title"]: movie.get("tmdb_lookup_status")
        for movie in primary_movies
    }
    unresolved = {
        title for title, status in statuses.items()
        if status in {"not_found", "error"}
    }
    page_indices = locate_title_pages(primary_texts, unresolved)
    if not page_indices:
        return primary_screenings

    year = infer_programme_year(primary_texts) or DEFAULT_YEAR
    fallback_screenings = []
    try:
        rendered_pages = render_pdf_pages(pdf_path, page_indices)
        for page_index in page_indices:
            response = call_mistral_image_ocr(rendered_pages[page_index])
            fallback_texts = normalize_texts(collect_page_texts(response))
            fallback_screenings.extend(
                parse_screenings(fallback_texts, year=year)
            )
    except Exception as error:
        print(
            "High-resolution OCR fallback skipped for "
            f"{Path(pdf_path).name}: {type(error).__name__}",
            file=sys.stderr,
        )
        return primary_screenings

    return reconcile_unresolved_titles(
        primary_screenings,
        fallback_screenings,
        statuses,
        lambda title: fetch_tmdb_details(title, tmdb_key),
    )


def extract_screenings(pdf_path: str) -> List[Dict[str, Any]]:
    texts = normalize_texts(extract_raw_texts(pdf_path))
    tmdb_key = os.getenv("TMDB_API_KEY", "").strip()
    rules = load_rules("rules.json")
    return build_screenings_from_texts(texts, tmdb_key, rules)


def extract_all(pdf_path: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    texts = normalize_texts(extract_raw_texts(pdf_path))
    screenings = parse_screenings(texts)
    tmdb_key = os.getenv("TMDB_API_KEY", "").strip()
    rules = load_rules("rules.json")
    movies_out = build_movies_from_texts(texts, screenings, tmdb_key)
    reconciled_screenings = apply_high_resolution_title_fallback(
        pdf_path,
        texts,
        screenings,
        movies_out,
        tmdb_key,
    )
    screenings_out = build_screenings(reconciled_screenings, tmdb_key, rules)
    if reconciled_screenings != screenings:
        movies_out = build_movies_from_texts(
            texts,
            reconciled_screenings,
            tmdb_key,
        )
    return screenings_out, movies_out


if __name__ == "__main__":
    data = extract_screenings(PDF_PATH)
    print(json.dumps(data, ensure_ascii=False, indent=2))
