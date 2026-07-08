"""Automated input-rejection coverage for FR-002 (T013).

mostly-blank PDF -> empty_page; full-page scan -> accepted by validation but
rejected pending the raster pipeline (T011 stub, T028 not built yet);
corrupt/encrypted -> unreadable; non-PDF upload -> unsupported_format.
Every rejection names the offending file.
"""

from __future__ import annotations

from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from cadmorph.api.app import create_app


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(data_dir=tmp_path / "data"), raise_server_exceptions=False)


def _vector_pdf(path: Path) -> Path:
    doc = fitz.open()
    page = doc.new_page()
    page.draw_line(fitz.Point(10, 10), fitz.Point(100, 100))
    page.insert_text(fitz.Point(20, 20), "D1 = 10 cm", fontsize=9)
    doc.save(path)
    doc.close()
    return path


def _mostly_blank_pdf(path: Path) -> Path:
    """A small, non-page-dominant image (~8% coverage) and nothing else —
    below the image-coverage floor, so this is an empty_page case, not a
    scan (T011: image coverage must DOMINATE the page to be a raster
    candidate, not merely be present)."""
    doc = fitz.open()
    page = doc.new_page()
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 16, 16))
    pix.clear_with(128)
    page.insert_image(fitz.Rect(0, 0, 200, 200), stream=pix.tobytes("png"))
    doc.save(path)
    doc.close()
    return path


def _full_page_scan_pdf(path: Path) -> Path:
    """A page-dominating embedded image and nothing else — a genuine scan
    candidate (T011: image coverage >= floor)."""
    doc = fitz.open()
    page = doc.new_page()
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 16, 16))
    pix.clear_with(128)
    page.insert_image(page.rect, stream=pix.tobytes("png"))
    doc.save(path)
    doc.close()
    return path


def _encrypted_pdf(path: Path) -> Path:
    doc = fitz.open()
    page = doc.new_page()
    page.draw_line(fitz.Point(10, 10), fitz.Point(50, 50))
    doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="pw", user_pw="pw")
    doc.close()
    return path


def _post(client: TestClient, old: Path, new: Path):
    with open(old, "rb") as fo, open(new, "rb") as fn:
        return client.post(
            "/api/v1/comparisons",
            files={"file_old": (old.name, fo, "application/pdf"),
                   "file_new": (new.name, fn, "application/pdf")},
        )


def _final_status(client: TestClient, comparison_id: str) -> dict:
    return client.get(f"/api/v1/comparisons/{comparison_id}").json()


def test_non_pdf_rejected_synchronously(client: TestClient, tmp_path: Path):
    dxf = tmp_path / "drawing.dxf"
    dxf.write_text("0\nSECTION\n", encoding="utf-8")
    vector = _vector_pdf(tmp_path / "ok.pdf")
    response = _post(client, dxf, vector)
    assert response.status_code == 400
    body = response.json()["error"]
    assert body["code"] == "unsupported_format"
    assert "drawing.dxf" in body["message"]


def test_mostly_blank_pdf_rejected_as_empty_page(client: TestClient, tmp_path: Path):
    blank = _mostly_blank_pdf(tmp_path / "blank.pdf")
    vector = _vector_pdf(tmp_path / "ok.pdf")
    response = _post(client, blank, vector)
    assert response.status_code == 202
    status = _final_status(client, response.json()["comparison_id"])
    assert status["state"] == "rejected"
    assert status["reason"] == "empty_page"
    assert "blank.pdf" in status["message"]


def test_full_page_scan_accepted_by_validation_but_pipeline_not_ready(
    client: TestClient, tmp_path: Path
):
    """T011: validation now correctly classifies a full-page scan as
    path="raster" (not rejected outright) — but T028's raster pipeline
    doesn't exist yet, so pipeline.py's stub guard must reject the job
    explicitly rather than silently extracting an empty vector graph."""
    scan = _full_page_scan_pdf(tmp_path / "scan.pdf")
    vector = _vector_pdf(tmp_path / "ok.pdf")
    response = _post(client, scan, vector)
    assert response.status_code == 202
    status = _final_status(client, response.json()["comparison_id"])
    assert status["state"] == "rejected"
    assert status["reason"] == "raster_path_not_yet_supported"
    assert "scan.pdf" in status["message"]


def test_corrupt_pdf_rejected(client: TestClient, tmp_path: Path):
    corrupt = tmp_path / "broken.pdf"
    corrupt.write_bytes(b"%PDF-1.7\n<< totally broken >>")
    vector = _vector_pdf(tmp_path / "ok.pdf")
    response = _post(client, vector, corrupt)
    assert response.status_code == 202
    status = _final_status(client, response.json()["comparison_id"])
    assert status["state"] == "rejected"
    assert status["reason"] in ("unreadable", "empty_page")
    assert "broken.pdf" in status["message"]


def test_encrypted_pdf_rejected(client: TestClient, tmp_path: Path):
    encrypted = _encrypted_pdf(tmp_path / "locked.pdf")
    vector = _vector_pdf(tmp_path / "ok.pdf")
    response = _post(client, vector, encrypted)
    assert response.status_code == 202
    status = _final_status(client, response.json()["comparison_id"])
    assert status["state"] == "rejected"
    assert status["reason"] == "unreadable"
    assert "locked.pdf" in status["message"]


def test_unknown_id_404(client: TestClient):
    response = client.get("/api/v1/comparisons/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
