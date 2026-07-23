import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from parsing.context import ParseContext
from parsing.screenings import (
    DEFAULT_YEAR,
    _parse_screenings_from_row,
    _update_context_from_row,
    normalize_title,
    parse_screenings,
)


def test_parse_screenings_from_row_expands_times():
    row = ["Film", "16h30 / 20h VOST"]
    mapping = {1: "2025-12-24"}
    context = ParseContext(current_cinema="LUZY – Le Vox", col_idx_to_iso=mapping)
    screenings = _parse_screenings_from_row(row, context)

    assert [s.time for s in screenings] == ["16h30", "20h"]
    assert [s.version for s in screenings] == [None, "VOST"]


def test_normalize_title_strips_duration_and_attached_annotations():
    assert normalize_title(
        "E.T. … 2h - Ciné plein air Hissez les Toiles"
    ) == "E.T."
    assert normalize_title("L'étranger - 2h") == "L'étranger"
    assert normalize_title("La fille de 2h à 3h") == "La fille de 2h à 3h"


def test_update_context_from_row_sets_date_mapping():
    row = ["MER 24", "JEU 25"]
    context = ParseContext(current_month=12)
    mapping = _update_context_from_row(row, context, 2025)

    assert context.current_month == 12
    assert mapping == {0: "2025-12-24", 1: "2025-12-25"}


def _programme_text(period: str) -> str:
    return f"""
{period}
Du 1 au 7 Juillet
| Les films de la semaine... | MER 1 |
| LUZY | |
| Film | 20h |
"""


def test_parse_screenings_detects_two_and_four_digit_programme_year():
    for period in ("01.07.26—28.07.26", "01.07.2026—28.07.2026"):
        screenings = parse_screenings([_programme_text(period)])

        assert [screening.date for screening in screenings] == ["2026-07-01"]


def test_parse_screenings_explicit_year_overrides_detected_year():
    screenings = parse_screenings(
        [_programme_text("01.07.26—28.07.26")],
        year=2031,
    )

    assert [screening.date for screening in screenings] == ["2031-07-01"]


def test_parse_screenings_uses_legacy_fallback_without_detectable_year():
    screenings = parse_screenings([_programme_text("Programme mensuel")])

    assert [screening.date for screening in screenings] == [
        f"{DEFAULT_YEAR}-07-01"
    ]
