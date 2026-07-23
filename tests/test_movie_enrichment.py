import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import api_clients
from movies import blurbs
from parsing.screenings import Screening


def test_extract_movie_blurbs_recovers_leading_duration():
    extracted = blurbs.extract_movie_blurbs([
        """
# JUSTE UNE ILLUSION
De Olivier Nakache - Comédie dramatique
1h56 Nous sommes en 1985.
"""
    ])

    assert extracted["JUSTE UNE ILLUSION"]["duration"] == "1h56"
    assert extracted["JUSTE UNE ILLUSION"]["blurb"] == "Nous sommes en 1985."


def test_duration_recovery_accepts_short_normal_and_whole_hour_films():
    for duration in ("0h35", "1h56", "2h", "5h59"):
        recovered = blurbs._recover_leading_duration({
            "duration": None,
            "blurb": f"{duration} Film description.",
        })

        assert recovered["duration"] == duration
        assert recovered["blurb"] == "Film description."


def test_duration_recovery_rejects_programme_clock_time():
    recovered = blurbs._recover_leading_duration({
        "duration": None,
        "blurb": "10h30 Séance jeune public.",
    })

    assert recovered["duration"] is None
    assert recovered["blurb"] == "10h30 Séance jeune public."


def test_meta_duration_uses_same_plausibility_bound():
    assert blurbs._parse_meta_line("De A - Drame - 0h35")["duration"] == "0h35"
    assert blurbs._parse_meta_line("De A - Drame - 2h")["duration"] == "2h"
    assert blurbs._parse_meta_line("De A - Drame - 10h30")["duration"] is None


def test_build_movies_coalesces_missing_pdf_fields_from_tmdb(monkeypatch):
    monkeypatch.setattr(
        blurbs,
        "fetch_tmdb_details",
        lambda _title, _key: {
            "tmdb_id": 123,
            "tmdb_lookup_status": "matched",
            "original_title": "Juste une illusion",
            "original_language": "fr",
            "director": "TMDB Director",
            "cast": "TMDB Cast",
            "genre": "TMDB Genre",
            "duration": "1h57",
            "blurb": "TMDB blurb",
            "yt_trailer_url": None,
            "release_date": "2026-04-15",
            "poster_url": None,
            "poster_url_w780": None,
            "backdrop_url": None,
        },
    )
    movies = blurbs.build_movies_from_texts(
        [
            """
# JUSTE UNE ILLUSION
De PDF Director - Comédie dramatique
1h56 PDF blurb.
"""
        ],
        [
            Screening(
                cinema="LUZY – Le Vox",
                movie_title="Juste une illusion",
                date="2026-07-01",
                time="20h",
                version=None,
            )
        ],
        "test-key",
    )

    assert movies == [
        {
            "movie_title": "Juste une illusion",
            "tmdb_id": 123,
            "tmdb_lookup_status": "matched",
            "original_title": "Juste une illusion",
            "original_language": "fr",
            "director": "PDF Director",
            "cast": "TMDB Cast",
            "genre": "Comédie dramatique",
            "duration": "1h56",
            "blurb": "PDF blurb.",
            "source": "pdf",
            "yt_trailer_url": None,
            "release_date": "2026-04-15",
            "poster_url": None,
            "poster_url_w780": None,
            "backdrop_url": None,
        }
    ]


def test_fetch_tmdb_details_exposes_positive_identity(monkeypatch):
    def fake_get(url):
        if "/search/movie" in url:
            return {
                "results": [
                    {
                        "id": 601,
                        "original_title": "E.T. the Extra-Terrestrial",
                        "original_language": "en",
                        "overview": "A visitor from space.",
                        "release_date": "1982-06-11",
                    }
                ]
            }
        return {
            "runtime": 115,
            "release_date": "1982-06-11",
            "genres": [{"name": "Science-fiction"}],
            "credits": {"crew": [], "cast": []},
            "videos": {"results": []},
        }

    monkeypatch.setattr(api_clients, "_http_get_json", fake_get)

    details = api_clients.fetch_tmdb_details("E.T.", "test-key")

    assert details["tmdb_id"] == 601
    assert details["tmdb_lookup_status"] == "matched"
    assert details["source"] == "tmdb"


def test_empty_tmdb_search_is_not_labeled_as_tmdb(monkeypatch):
    monkeypatch.setattr(
        api_clients,
        "_http_get_json",
        lambda _url: {"results": []},
    )

    details = api_clients.fetch_tmdb_details("Contaminated title", "test-key")

    assert details["tmdb_id"] is None
    assert details["tmdb_lookup_status"] == "not_found"
    assert details["source"] is None


def test_tmdb_detail_failure_retains_identity_and_reports_error(monkeypatch):
    def fake_get(url):
        if "/search/movie" in url:
            return {
                "results": [
                    {
                        "id": 601,
                        "original_title": "E.T. the Extra-Terrestrial",
                        "original_language": "en",
                    }
                ]
            }
        raise OSError("details unavailable")

    monkeypatch.setattr(api_clients, "_http_get_json", fake_get)

    details = api_clients.fetch_tmdb_details("E.T.", "test-key")

    assert details["tmdb_id"] == 601
    assert details["tmdb_lookup_status"] == "error"
