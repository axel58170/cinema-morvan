"""Build a canonical, machine-readable programme document.

The exporter is intentionally independent from OCR/layout parsing.  It accepts the
existing screening and movie records, preserves source fields, and produces stable
IDs and normalized dates/times for downstream applications.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Dict, Iterable, List, Mapping, Optional

_TIME_RE = re.compile(r"^(?P<hour>\d{1,2})\s*(?P<separator>[h:])\s*(?P<minute>\d{2})?$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(value: str) -> str:
    import unicodedata

    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return _SLUG_RE.sub("-", normalized.lower()).strip("-") or "unknown"


def _stable_id(*parts: str) -> str:
    readable = "_".join(_slug(part) for part in parts if part)
    digest = hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()[:8]
    return f"{readable}_{digest}"


def _normalize_time(value: str) -> tuple[str, Optional[str]]:
    match = _TIME_RE.match((value or "").strip())
    if not match:
        return value, f"Unrecognised screening time: {value!r}"
    hour = int(match.group("hour"))
    minute_text = match.group("minute")
    if match.group("separator") == ":" and minute_text is None:
        return value, f"Unrecognised screening time: {value!r}"
    minute = int(minute_text or "0")
    if hour > 23 or minute > 59:
        return value, f"Invalid screening time: {value!r}"
    return f"{hour:02d}:{minute:02d}", None


def _movie_id(title: str) -> str:
    return _stable_id(title)


def build_program_document(
    screenings: Iterable[Mapping[str, Any]],
    movies: Iterable[Mapping[str, Any]],
    *,
    source_filename: Optional[str] = None,
    source_url: Optional[str] = None,
    extracted_at: Optional[str] = None,
) -> Dict[str, Any]:
    warnings: List[Dict[str, Any]] = []
    venue_by_name: Dict[str, Dict[str, Any]] = {}
    movie_by_title: Dict[str, Dict[str, Any]] = {}

    for raw_movie in movies:
        movie = dict(raw_movie)
        title = str(movie.get("title") or movie.get("movie_title") or "").strip()
        if not title:
            warnings.append({"type": "movie_without_title", "record": movie})
            continue
        lookup_status = movie.get("tmdb_lookup_status")
        if lookup_status in {"not_found", "error"}:
            warnings.append({
                "type": "movie_tmdb_lookup_unresolved",
                "title": title,
                "status": lookup_status,
            })
        movie.setdefault("id", _movie_id(title))
        movie.setdefault("title", title)
        movie_by_title[title] = movie

    normalized_screenings: List[Dict[str, Any]] = []
    dates: List[str] = []
    for raw in screenings:
        cinema = str(raw.get("cinema") or "").strip()
        title = str(raw.get("movie_title") or raw.get("title") or "").strip()
        date = str(raw.get("date") or "").strip()
        raw_time = str(raw.get("time") or "").strip()
        version = str(raw.get("version") or "").strip() or None

        if not cinema or not title or not date or not raw_time:
            warnings.append({"type": "incomplete_screening", "record": dict(raw)})
            continue

        try:
            datetime.strptime(date, "%Y-%m-%d")
            dates.append(date)
        except ValueError:
            warnings.append({"type": "invalid_date", "value": date, "record": dict(raw)})

        time, time_warning = _normalize_time(raw_time)
        if time_warning:
            warnings.append({"type": "invalid_time", "message": time_warning, "record": dict(raw)})

        venue = venue_by_name.setdefault(
            cinema,
            {"id": _stable_id(cinema), "name": cinema},
        )
        movie = movie_by_title.setdefault(
            title,
            {"id": _movie_id(title), "title": title},
        )
        item = dict(raw)
        item.update(
            {
                "id": _stable_id(cinema, date, time, title, version or ""),
                "venue_id": venue["id"],
                "movie_id": movie["id"],
                "date": date,
                "time": time,
                "version": version,
            }
        )
        normalized_screenings.append(item)

    generated_at = extracted_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    programme = {
        "schema_version": "1.0",
        "extracted_at": generated_at,
        "source_filename": source_filename,
        "source_url": source_url,
        "period_start": min(dates) if dates else None,
        "period_end": max(dates) if dates else None,
    }

    return {
        "programme": programme,
        "venues": sorted(venue_by_name.values(), key=lambda item: item["name"]),
        "movies": sorted(movie_by_title.values(), key=lambda item: item["title"]),
        "screenings": sorted(
            normalized_screenings,
            key=lambda item: (item["date"], item["time"], item["venue_id"], item["movie_id"]),
        ),
        "warnings": warnings,
    }
