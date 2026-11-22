"""
Testa a API de ponta a ponta com as fontes externas simuladas
(o modelo roda de verdade). Requer fastapi + httpx.
"""
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
os.environ.setdefault("SENTINEL_HUB_CLIENT_ID", "test")
os.environ.setdefault("SENTINEL_HUB_CLIENT_SECRET", "test")

from fastapi.testclient import TestClient  # noqa: E402

import api.app as app_module  # noqa: E402
from carbon_core import carbon_balance  # noqa: E402
from carbon_core.tests.test_carbon_balance import CERRADO  # noqa: E402

app_module.SENTINEL_HUB_CLIENT_ID = app_module.SENTINEL_HUB_CLIENT_ID or "test"
app_module.SENTINEL_HUB_CLIENT_SECRET = app_module.SENTINEL_HUB_CLIENT_SECRET or "test"


def fake_from_location(latitude=0, longitude=0, start_date=None, end_date=None, client_id=None, client_secret=None,
                       crop_type="generic", clay_fraction=None, temperature=None, precipitation=None,
                       buffer_size=0.01, soc_stock=None, management=None, scenario=None, years=20,
                       n_simulations=300, **_):
    r = carbon_balance.calculate_annual_carbon_balance(
        ndvi_mean=0.6, clay_fraction=clay_fraction or 0.4, crop_type=crop_type,
        soc_stock=soc_stock or 48.0, climate=CERRADO, management=management,
        scenario=scenario, years=years, n_simulations=n_simulations,
    )
    r.update(ndvi_timeseries={"dates": ["2025-01-01", "2025-06-01"], "values": [0.5, 0.7]},
             clay_fraction_used=clay_fraction or 0.4, temperature_used=22.3, precipitation_used=1480,
             crop_type_used=crop_type, data_sources={"soil": "soilgrids_250m", "climate": "terraclimate"})
    return r


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(app_module, "calculate_annual_carbon_balance_from_location", fake_from_location)
    return TestClient(app_module.app)


def body(**kw):
    end = date.today() - timedelta(days=1)
    b = {
        "coordinates": [{"lat": -15.80, "lon": -47.90}, {"lat": -15.80, "lon": -47.88},
                        {"lat": -15.82, "lon": -47.88}, {"lat": -15.82, "lon": -47.90}],
        "start_date": (end - timedelta(days=365)).isoformat(),
        "end_date": end.isoformat(),
        "crop_type": "soy_corn",
        "management": {"tillage": "conventional"},
        "scenario": {"tillage": "no_till", "cover_crop": True},
    }
    b.update(kw)
    return b


def test_center_mode_with_scenario(client):
    r = client.post("/api/calculate", json=body())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["analysis_mode"] == "center"
    assert d["scenario"]["additional_tCO2e_ha_yr"] > 0
    assert len(d["trajectory"]["scenario_tC_ha"]) == 21


def test_tiles_mode_aggregates_scenario(client):
    r = client.post("/api/calculate", json=body(analysis_mode="tiles", max_tiles=4))
    assert r.status_code == 200, r.text
    s = r.json()["summary"]
    assert "scenario" in s and "trajectory" in s and s["soc_stock_initial_tC_ha"] > 0


def test_invalid_dates_rejected(client):
    r = client.post("/api/calculate", json=body(start_date="2025-06-01", end_date="2025-01-01"))
    assert r.status_code == 422


def test_invalid_tillage_rejected(client):
    r = client.post("/api/calculate", json=body(management={"tillage": "arado"}))
    assert r.status_code == 422


def test_yield_and_lab_fields_accepted(client, monkeypatch):
    seen = {}

    def spy(**kw):
        seen.update(kw)
        return fake_from_location(**kw)

    monkeypatch.setattr(app_module, "calculate_annual_carbon_balance_from_location", spy)
    r = client.post("/api/calculate", json=body(
        yield_main=65, yield_second=110, yield_unit="sc_ha",
        soil_lab={"value": 3.2, "unit": "mo_pct", "depth_cm": 20},
    ))
    assert r.status_code == 200, r.text
    assert seen["yield_main_t"] == pytest.approx(3.9)
    assert seen["yield_second_t"] == pytest.approx(6.6)
    assert seen["soil_lab"]["unit"] == "mo_pct"


def test_implausible_lab_value_rejected(client):
    r = client.post("/api/calculate", json=body(soil_lab={"value": 40, "unit": "mo_pct"}))
    assert r.status_code == 422


def test_site_and_app_routes(client):
    site = client.get("/")
    assert site.status_code == 200 and "CarbonBalance" in site.text and 'href="/app"' in site.text
    app_page = client.get("/app")
    assert app_page.status_code == 200 and 'id="map"' in app_page.text
