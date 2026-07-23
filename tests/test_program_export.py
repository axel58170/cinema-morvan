import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from program_export import _normalize_time, build_program_document


def test_normalize_time_accepts_existing_and_explicit_minute_formats():
    assert _normalize_time("20h") == ("20:00", None)
    assert _normalize_time("9h05") == ("09:05", None)
    assert _normalize_time("9:05") == ("09:05", None)


def test_normalize_time_warns_for_invalid_ranges_and_formats():
    for value in ("24h", "12h60", "9:", "later"):
        normalized, warning = _normalize_time(value)
        assert normalized == value
        assert warning is not None


def test_program_document_links_records_and_sets_metadata():
    document = build_program_document(
        [
            {
                "cinema": "LUZY – Le Vox",
                "movie_title": "Arco",
                "date": "2026-07-22",
                "time": "20h",
                "version": "VF",
            }
        ],
        [{"movie_title": "Arco", "duration": "1h28"}],
        source_filename="programme.pdf",
        source_url="https://example.test/programme.pdf",
        extracted_at="2026-07-22T12:00:00+00:00",
    )

    screening = document["screenings"][0]
    assert screening["time"] == "20:00"
    assert screening["venue_id"] == document["venues"][0]["id"]
    assert screening["movie_id"] == document["movies"][0]["id"]
    assert document["movies"][0]["duration"] == "1h28"
    assert document["programme"] == {
        "schema_version": "1.0",
        "extracted_at": "2026-07-22T12:00:00+00:00",
        "source_filename": "programme.pdf",
        "source_url": "https://example.test/programme.pdf",
        "period_start": "2026-07-22",
        "period_end": "2026-07-22",
    }
    assert "events" not in document


def test_program_document_warns_for_invalid_and_incomplete_inputs():
    document = build_program_document(
        [
            {
                "cinema": "LUZY – Le Vox",
                "movie_title": "Arco",
                "date": "not-a-date",
                "time": "25h",
            },
            {"cinema": "LUZY – Le Vox", "movie_title": "Missing details"},
        ],
        [{"duration": "1h28"}],
    )

    assert {warning["type"] for warning in document["warnings"]} == {
        "movie_without_title",
        "invalid_date",
        "invalid_time",
        "incomplete_screening",
    }
    assert len(document["screenings"]) == 1
    assert "events" not in document


def test_program_document_warns_only_for_attempted_unresolved_movie_lookups():
    document = build_program_document(
        [],
        [
            {"movie_title": "Offline", "tmdb_lookup_status": "not_requested"},
            {"movie_title": "Missing", "tmdb_lookup_status": "not_found"},
            {"movie_title": "Failed", "tmdb_lookup_status": "error"},
        ],
    )

    assert document["warnings"] == [
        {
            "type": "movie_tmdb_lookup_unresolved",
            "title": "Missing",
            "status": "not_found",
        },
        {
            "type": "movie_tmdb_lookup_unresolved",
            "title": "Failed",
            "status": "error",
        },
    ]
