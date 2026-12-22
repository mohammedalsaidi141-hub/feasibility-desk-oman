# -*- coding: utf-8 -*-
"""v0.9 gap 5: downloadable PDF feasibility report."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import adapter  # noqa: E402
import report_pdf  # noqa: E402

REQUIRED = ["Total capital investment (TCI)", "Annual variable operating cost", "Annual fixed operating cost", "Annual revenue",
            "Net profit", "Unit production cost", "Minimum selling price (MSP)", "Net present value (NPV)",
            "Internal rate of return (IRR)", "Return on investment (ROI)", "Simple payback", "Discounted payback",
            "Break-even production capacity"]
SECTIONS = ["1. Project specification", "2. Economic performance indicators", "3. Annual and cumulative cash flows",
            "4. Capital and operating costs", "5. Location", "6. Taxes, incentives and financing", "7. Scenarios",
            "8. Sensitivity", "9. Assumptions and sources", "10. Limitations"]


def test_kpis_cover_section_3_and_match_the_engine():
    r = adapter.evaluate({"process": "methanol"})
    k = {n: (v, b) for n, v, b in report_pdf.kpis(r)}
    assert set(REQUIRED) <= set(k)
    p = r["profitability"]
    assert k["Total capital investment (TCI)"][0] == "USD " + f"{p['tci_usd'] / 1e6:,.1f}" + " M"
    assert k["Minimum selling price (MSP)"][0].startswith(f"{r['pricing']['breakeven_price']:,.1f}")
    assert k["Internal rate of return (IRR)"][0] == f"{p['irr'] * 100:.1f}%"


@pytest.mark.parametrize("cfg", [{"process": "methanol"}, {"process": "methanol", "site": "Muscat (Rusayl Industrial City)"}, {}])
def test_pdf_has_every_section(cfg):
    fitz = pytest.importorskip("fitz")
    pdf, fn = report_pdf.build(cfg)
    assert pdf[:5] == b"%PDF-" and fn.endswith(".pdf")
    doc = fitz.open(stream=pdf, filetype="pdf")
    assert 4 <= len(doc) <= 14
    text = " ".join(pg.get_text() for pg in doc)
    for s in SECTIONS + REQUIRED:
        assert s in text, s
    assert "https://" in text and "Realistic" in text and "Pessimistic" in text


def test_pdf_endpoint():
    from fastapi.testclient import TestClient
    import server
    c = TestClient(server.app)
    r = c.post("/api/report.pdf", json={"process": "methanol"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert "attachment" in r.headers["content-disposition"] and r.content[:5] == b"%PDF-"
    assert c.post("/api/report.pdf", json={"process": "nope"}).status_code == 400
