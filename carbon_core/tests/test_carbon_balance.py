"""
Testes do modelo (não precisam de Sentinel Hub nem Earth Engine).
Rodar:  python -m pytest carbon_core/tests -q
"""
import sys
import time
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from carbon_core import rothc
from carbon_core.carbon_balance import calculate_annual_carbon_balance
from carbon_core.climate import build_monthly_climate, annual_summary
from carbon_core.management import Management, carbon_inputs, get_crop, management_factors

# Clima típico de Cerrado (chuvas out-mar, seca jun-ago)
CERRADO = {
    "temp":   [25, 25, 24, 22, 20, 18, 18, 20, 22, 24, 25, 25],
    "precip": [250, 200, 180, 90, 60, 20, 15, 25, 60, 130, 200, 250],
    "pet":    [130, 120, 120, 100, 90, 80, 90, 110, 125, 135, 130, 130],
}


def run(**kw):
    args = dict(ndvi_mean=0.65, clay_fraction=0.45, crop_type="soy_corn",
                soc_stock=50.0, climate=CERRADO, n_simulations=0)
    args.update(kw)
    return calculate_annual_carbon_balance(**args)


# ---------------------------------------------------------------- RothC

def test_equilibrium_is_stable():
    """Um solo já em equilíbrio com a entrada atual não deve ganhar nem perder C."""
    clay, inp = 40.0, 5.0
    a = rothc.temperature_modifier(CERRADO["temp"])
    b = rothc.moisture_modifier(CERRADO["precip"], CERRADO["pet"], clay)
    fb, fh = rothc.clay_partition(clay)
    A, bb = rothc.annual_map(
        rothc._monthly_matrices(a * b * 0.6, fb, fh),
        rothc._input_vector(np.full(12, inp / 12), 1.44),
    )
    active = float(rothc.equilibrium_pools(A, bb).sum())
    s_eq = active
    for _ in range(100):                      # S = ativo + IOM(S)
        s_eq = active + float(rothc.inert_organic_matter(s_eq))
    r = rothc.simulate(s_eq, clay, CERRADO["temp"], CERRADO["precip"], CERRADO["pet"], inp, years=1)
    assert abs(float(r["delta_soc_first_year"])) < 1e-6


def test_more_input_means_more_carbon():
    deltas = [float(rothc.simulate(50, 40, CERRADO["temp"], CERRADO["precip"], CERRADO["pet"], i)["delta_soc_first_year"])
              for i in (1, 3, 5, 8)]
    assert deltas == sorted(deltas)


def test_low_input_gives_loss():
    """Diferente do modelo antigo, o ΔSOC pode (e deve) ficar negativo."""
    r = rothc.simulate(60, 40, CERRADO["temp"], CERRADO["precip"], CERRADO["pet"], 1.0)
    assert float(r["delta_soc_first_year"]) < 0


def test_mass_balance():
    """ΔSOC = entrada - respiração."""
    r = rothc.simulate(50, 40, CERRADO["temp"], CERRADO["precip"], CERRADO["pet"], 4.0)
    assert float(r["respiration_first_year"]) == pytest.approx(4.0 - float(r["delta_soc_first_year"]))


def test_warmer_climate_loses_more():
    hot = [t + 3 for t in CERRADO["temp"]]
    a = float(rothc.simulate(50, 40, CERRADO["temp"], CERRADO["precip"], CERRADO["pet"], 4.0)["delta_soc_first_year"])
    b = float(rothc.simulate(50, 40, hot, CERRADO["precip"], CERRADO["pet"], 4.0)["delta_soc_first_year"])
    assert b < a


def test_clay_effect_is_continuous():
    """Sem 'degraus' de argila (o modelo antigo pulava de 0.15 para 0.25 em 20%)."""
    a = run(clay_fraction=0.199)["delta_soc_tC_ha"]
    b = run(clay_fraction=0.201)["delta_soc_tC_ha"]
    assert abs(a - b) < 0.01


def test_moisture_modifier_bounds():
    b = rothc.moisture_modifier(CERRADO["precip"], CERRADO["pet"], 40)
    assert np.all((b >= 0.2) & (b <= 1.0))
    assert b[0] == 1.0          # janeiro chuvoso: sem limitação
    assert b[6] < 1.0           # julho seco: decomposição limitada


def test_vectorized_matches_scalar():
    clays = np.array([15.0, 40.0, 60.0])
    vec = rothc.simulate(np.full(3, 50.0), clays, CERRADO["temp"], CERRADO["precip"], CERRADO["pet"], np.full(3, 4.0))
    for i, c in enumerate(clays):
        one = rothc.simulate(50.0, c, CERRADO["temp"], CERRADO["precip"], CERRADO["pet"], 4.0)
        assert float(vec["delta_soc_first_year"][i]) == pytest.approx(float(one["delta_soc_first_year"]))


# ---------------------------------------------------------------- Manejo

def test_no_till_beats_conventional():
    r = run(management=Management("conventional"), scenario=Management("no_till"))
    assert r["scenario"]["additional_tC_ha"] > 0


def test_cover_crop_and_manure_add_carbon():
    base = Management("no_till")
    cover = run(management=base, scenario=Management("no_till", cover_crop=True))["scenario"]["additional_tC_ha"]
    manure = run(management=base, scenario=Management("no_till", organic_amendment=True))["scenario"]["additional_tC_ha"]
    assert 0 < cover < manure


def test_same_management_scenario_adds_nothing():
    m = Management("reduced", cover_crop=True)
    r = run(management=m, scenario=m)
    assert abs(r["scenario"]["additional_tC_ha"]) < 1e-6


def test_pasture_and_coffee_are_not_tilled():
    for crop in ("pasture", "coffee"):
        mf = management_factors(Management("conventional"), get_crop(crop), 1500)
        assert mf["management"].tillage == "no_till"


def test_dry_climate_uses_dry_factors():
    crop = get_crop("soybean")
    assert management_factors(Management("no_till"), crop, 800)["f_mg"] == 1.04
    assert management_factors(Management("no_till"), crop, 1500)["f_mg"] == 1.10


def test_carbon_inputs_breakdown():
    i = carbon_inputs(10.0, get_crop("soybean"))
    assert i["total_tC_ha"] == pytest.approx(i["residue_tC_ha"] + i["root_tC_ha"] + i["rhizodeposition_tC_ha"])
    assert i["residue_tC_ha"] == pytest.approx(10 * (1 - 0.42) * 0.45)


# ---------------------------------------------------------------- Clima

def test_manual_climate_matches_inputs():
    c = build_monthly_climate(24.0, 1500.0)
    s = annual_summary(c)
    assert s["temperature"] == 24.0 and s["precipitation"] == 1500
    assert all(p > 0 for p in c["pet"])


def test_manual_override_keeps_seasonality():
    c = build_monthly_climate(None, 1000.0, monthly=CERRADO)
    assert sum(c["precip"]) == pytest.approx(1000, abs=1)
    assert c["precip"][0] > c["precip"][6]       # continua chovendo mais em janeiro


# ---------------------------------------------------------------- Incerteza

def test_monte_carlo_is_fast_and_brackets_estimate():
    t = time.time()
    r = run(n_simulations=2000, scenario=Management("no_till", cover_crop=True))
    assert time.time() - t < 5
    u = r["uncertainty"]["delta_soc_tC_ha"]
    assert u["ci_95_lower"] < r["delta_soc_tC_ha"] < u["ci_95_upper"]
    assert "scenario_additional_tCO2e_ha_yr" in r["uncertainty"]


def test_result_has_expected_keys():
    r = run()
    for k in ("biomass_t_ha", "carbon_input_tC_ha", "carbon_loss_tC_ha", "delta_soc_tC_ha",
              "co2e_t_ha", "soc_stock_initial_tC_ha", "trajectory", "management_used"):
        assert k in r
    assert r["co2e_t_ha"] == pytest.approx(r["delta_soc_tC_ha"] * 3.67, abs=0.01)


# ---------------------------------------------------------------- Dados do produtor

from carbon_core.management import biomass_from_yield, yield_to_tonnes  # noqa: E402
from carbon_core.soil_lab import soc_stock_from_lab, estimate_bulk_density  # noqa: E402


def test_yield_conversion_sacks():
    assert yield_to_tonnes(60, "sc_ha") == pytest.approx(3.6)
    assert yield_to_tonnes(3.6, "t_ha") == pytest.approx(3.6)


def test_soy_corn_yield_gives_realistic_biomass():
    """65 sc soja + 110 sc milho: biomassa aérea total ~18-21 t MS/ha."""
    b = biomass_from_yield("soy_corn", yield_to_tonnes(65, "sc_ha"), yield_to_tonnes(110, "sc_ha"))
    assert 18 <= b["biomass_t_ha"] <= 21
    single = biomass_from_yield("soy_corn", yield_to_tonnes(65, "sc_ha"))
    assert single["inputs"]["total_tC_ha"] < b["inputs"]["total_tC_ha"]


def test_yield_overrides_ndvi_and_narrows_uncertainty():
    ndvi_run = run(n_simulations=1000)
    yield_run = run(n_simulations=1000, yield_main_t=3.9, yield_second_t=6.6)
    assert yield_run["biomass_source"] == "yield" and ndvi_run["biomass_source"] == "ndvi"
    w = lambda r: r["uncertainty"]["carbon_input_tC_ha"]["ci_95_upper"] - r["uncertainty"]["carbon_input_tC_ha"]["ci_95_lower"]
    assert w(yield_run) < w(ndvi_run)


def test_higher_yield_more_carbon():
    lo = run(yield_main_t=2.5)["delta_soc_tC_ha"]
    hi = run(yield_main_t=4.5)["delta_soc_tC_ha"]
    assert hi > lo


def test_pasture_ignores_yield():
    r = run(crop_type="pasture", yield_main_t=5.0)
    assert r["biomass_source"] == "ndvi"


def test_lab_organic_matter_to_stock():
    # MO 3% -> C 17,4 g/kg; densidade 1,2; 0-20 cm = 41,8 t; extrapolado 0-30 = 41,8 * 1,4
    r = soc_stock_from_lab(3.0, "mo_pct", depth_cm=20, bulk_density=1.2)
    assert r["carbon_g_kg"] == pytest.approx(17.4, abs=0.05)
    assert r["soc_stock_tC_ha"] == pytest.approx(3.0 * 10 / 1.724 * 1.2 * 20 * 0.1 * 1.4, abs=0.1)
    assert not r["bulk_density_estimated"]


def test_lab_units_are_consistent():
    pct = soc_stock_from_lab(2.0, "c_pct", 20, 1.2)["soc_stock_tC_ha"]
    gkg = soc_stock_from_lab(20.0, "c_g_kg", 20, 1.2)["soc_stock_tC_ha"]
    assert pct == gkg
    # g/dm³ dispensa densidade: 34,48 g/dm³ de MO = 20 g C/dm³ ≈ C 16,7 g/kg com densidade 1,2
    vol = soc_stock_from_lab(34.48, "mo_g_dm3", 20)["soc_stock_tC_ha"]
    assert vol == pytest.approx(soc_stock_from_lab(20 / 1.2, "c_g_kg", 20, 1.2)["soc_stock_tC_ha"], abs=0.2)


def test_lab_density_estimated_from_clay():
    r = soc_stock_from_lab(3.0, "mo_pct", 20, None, clay_fraction=0.6)
    assert r["bulk_density_estimated"] and r["bulk_density"] == estimate_bulk_density(0.6)
    assert estimate_bulk_density(0.1) > estimate_bulk_density(0.6)


def test_lab_rejects_bad_input():
    with pytest.raises(ValueError):
        soc_stock_from_lab(3.0, "xyz")
    with pytest.raises(ValueError):
        soc_stock_from_lab(-1, "mo_pct")


# ---------------------------------------------------------------- Calibração (Cerrado)

from carbon_core.calibration import cerrado  # noqa: E402
from carbon_core.management import K_SCALE  # noqa: E402


def test_calibration_reproduces_native_cerrado_and_validates():
    rep = cerrado.run(write=False, verbose=False)
    assert abs(rep["fit"]["cerrado_model"] - rep["fit"]["cerrado_obs"]) < 0.5
    # validação independente nos talhões de plantio direto
    assert rep["validation_nt"]["rmse_tC_ha"] < rep["validation_nt_uncalibrated"]["rmse_tC_ha"] / 3
    assert rep["validation_nt"]["rrmse_pct"] < 15


def test_calibrated_k_scale_is_applied():
    rep = cerrado.run(write=False, verbose=False)
    assert 0.3 < K_SCALE < 0.8
    assert K_SCALE == pytest.approx(rep["k_scale"], abs=0.01)   # params.json em dia com os dados


def test_saturation_warning():
    r = run(soc_stock=80.0, clay_fraction=0.45, scenario=Management("no_till", cover_crop=True))
    assert any("saturação" in w for w in r["warnings"])
