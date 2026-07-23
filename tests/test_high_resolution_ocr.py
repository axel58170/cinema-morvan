import json
from io import StringIO
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import api_clients
import parse_program
from ocr import high_resolution
from ocr.high_resolution import (
    locate_title_pages,
    reconcile_unresolved_titles,
    render_pdf_pages,
)
from parsing.screenings import Screening


def _screening(title):
    return Screening(
        cinema="LUZY – Le Vox",
        movie_title=title,
        date="2026-07-15",
        time="20h",
        version=None,
    )


def test_reconciliation_accepts_positive_fallback_identity():
    reconciled = reconcile_unresolved_titles(
        [_screening("Le cornet")],
        [_screening("Le corset")],
        {"Le cornet": "not_found"},
        lambda title: {
            "tmdb_id": 42 if title == "Le corset" else None,
            "tmdb_lookup_status": "matched",
        },
    )

    assert [item.movie_title for item in reconciled] == ["Le corset"]


def test_reconciliation_ignores_fallback_typo_for_resolved_primary():
    reconciled = reconcile_unresolved_titles(
        [_screening("Resolved film")],
        [_screening("Resolved fiim")],
        {"Resolved film": "matched"},
        lambda _title: {
            "tmdb_id": 99,
            "tmdb_lookup_status": "matched",
        },
    )

    assert [item.movie_title for item in reconciled] == ["Resolved film"]


def test_reconciliation_keeps_unresolved_title_without_positive_identity():
    reconciled = reconcile_unresolved_titles(
        [_screening("Le cornet")],
        [_screening("Le corset")],
        {"Le cornet": "not_found"},
        lambda _title: {
            "tmdb_id": None,
            "tmdb_lookup_status": "not_found",
        },
    )

    assert [item.movie_title for item in reconciled] == ["Le cornet"]


def test_title_page_location_deduplicates_pages():
    pages = locate_title_pages(
        [
            "LE CORNET and another unresolved title",
            "A resolved film",
            "Le cornet again",
        ],
        ["Le cornet", "Another unresolved title"],
    )

    assert pages == [0, 2]


def test_image_ocr_request_uses_image_document_without_credential_leak(
    monkeypatch,
):
    captured = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def read(self):
            return b'{"pages": []}'

    def fake_urlopen(request):
        captured["request"] = request
        return Response()

    monkeypatch.setenv("MISTRAL_API_KEY", "private-test-key")
    monkeypatch.setattr(api_clients.urllib.request, "urlopen", fake_urlopen)

    assert api_clients.call_mistral_image_ocr(b"PNG") == {"pages": []}
    request = captured["request"]
    payload = json.loads(request.data)
    assert payload == {
        "model": "mistral-ocr-latest",
        "document": {
            "type": "image_url",
            "image_url": "data:image/png;base64,UE5H",
        },
        "include_image_base64": False,
    }
    assert request.get_header("Authorization") == "Bearer private-test-key"
    assert "private-test-key" not in request.full_url
    assert b"private-test-key" not in request.data


def test_render_pdf_pages_falls_back_to_pdftoppm(monkeypatch):
    commands = []

    def missing_pdfium(_name):
        raise ModuleNotFoundError("pypdfium2")

    def fake_run(command, **options):
        commands.append((command, options))
        Path(command[-1] + ".png").write_bytes(
            f"page-{command[2]}".encode()
        )

    monkeypatch.setattr(high_resolution.importlib, "import_module", missing_pdfium)
    monkeypatch.setattr(high_resolution.shutil, "which", lambda _name: "/usr/bin/pdftoppm")
    monkeypatch.setattr(high_resolution.subprocess, "run", fake_run)

    rendered = render_pdf_pages("/safe/input.pdf", [2, 0, 2], dpi=360)

    assert rendered == {0: b"page-1", 2: b"page-3"}
    assert [command[0][1:10] for command in commands] == [
        ["-f", "1", "-l", "1", "-r", "360", "-png", "-singlefile", "/safe/input.pdf"],
        ["-f", "3", "-l", "3", "-r", "360", "-png", "-singlefile", "/safe/input.pdf"],
    ]
    assert all(options == {"check": True, "capture_output": True} for _, options in commands)


def test_render_pdf_pages_reports_dual_backend_failure(monkeypatch):
    monkeypatch.setattr(
        high_resolution.importlib,
        "import_module",
        lambda _name: (_ for _ in ()).throw(ModuleNotFoundError("pypdfium2")),
    )
    monkeypatch.setattr(high_resolution.shutil, "which", lambda _name: None)

    try:
        render_pdf_pages("input.pdf", [0])
    except RuntimeError as error:
        assert "No PDF rendering backend is available" in str(error)
    else:
        raise AssertionError("Expected a rendering backend error")


def test_fallback_diagnostic_preserves_primary_screenings(monkeypatch):
    primary = [_screening("Le cornet")]
    stderr = StringIO()
    monkeypatch.setattr(
        parse_program,
        "render_pdf_pages",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            RuntimeError("/secret/path and credentials")
        ),
    )
    monkeypatch.setattr(parse_program.sys, "stderr", stderr)

    result = parse_program.apply_high_resolution_title_fallback(
        "/private/documents/programme.pdf",
        ["LE CORNET"],
        primary,
        [{"movie_title": "Le cornet", "tmdb_lookup_status": "not_found"}],
        "secret-key",
    )

    assert result == primary
    assert stderr.getvalue() == (
        "High-resolution OCR fallback skipped for "
        "programme.pdf: RuntimeError\n"
    )
    assert "/private/documents" not in stderr.getvalue()
    assert "secret-key" not in stderr.getvalue()
