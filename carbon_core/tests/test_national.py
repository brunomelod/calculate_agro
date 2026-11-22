"""
Testes da cobertura nacional: regimes climáticos do IPCC, biomas, pastagem,
arroz irrigado, histórico de uso da terra, Landsat e calibração por bioma.
Não precisam de Sentinel Hub nem Earth Engine.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from carbon_core import land_use as lu, rothc
from carbon_core.calibration import biomes as cal_biomes
from carbon_core.carbon_balance import _merge_landsat, calculate_annual_carbon_balance
from carbon_core.management import (K_SCALE, Management, biome_calibration, biomass_from_yield, climate_regime,
                                    get_crop, management_factors)

CERRADO = {
    "temp":   [25, 25, 24, 22, 20, 18, 18, 20, 22, 24, 25, 25],
    "precip": [250, 200, 180, 90, 60, 20, 15, 25, 60, 130, 200, 250],
    "pet":    [130, 120, 120, 100, 90, 80, 90, 110, 125, 135, 130, 130],
}
# Planalto gaúcho: ~17 °C, chuva bem distribuída
SUL = {
    "temp":   [22, 22, 20, 17, 14, 12, 12, 13, 15, 17, 19, 21],
    "precip": [150, 140, 130, 130, 140, 150, 150, 140, 160, 180, 140, 140],
    "pet":    [130, 110, 95, 65, 45, 32, 33, 42, 55, 80, 100, 125],
}


def run(**kw):
    args = dict(ndvi_mean=0.65, clay_fraction=0.45, crop_type="soy_corn",
                soc_stock=50.0, climate=CERRADO, n_simulations=0)
    args.update(kw)
    return calculate_annual_carbon_balance(**args)


# ------------------------------------------------------------ regime climático

def test_climate_regimes():
    assert climate_regime(1500, 24.0) == ("tropical", "moist")
    assert climate_regime(800, 24.0) == ("tropical", "dry")
    assert climate_regime(1700, 17.0, 900) == ("warm_temperate", "moist")
    assert climate_regime(600, 16.0, 900) == ("warm_temperate", "dry")
    assert climate_regime(1500, 21.0, elevation_m=1100) == ("tropical_montane", "moist")
    assert climate_regime(1500) == ("tropical", "moist")      # sem temperatura: comportamento anterior


def test_regime_factors_ipcc_2019():
    crop = get_crop("soybean")
    sul = management_factors(Management("reduced"), crop, 1800, mean_temp_c=17.0, annual_pet_mm=900)
    assert sul["temperature_regime"] == "warm_temperate" and sul["f_mg"] == 1.05
    trop = management_factors(Management("reduced"), crop, 1800, mean_temp_c=24.0)
    assert trop["f_mg"] == 1.04
    mont = management_factors(Management("no_till", cover_crop=True), crop, 1500, mean_temp_c=21.0, elevation_m=1100)
    assert mont["f_i"] == 1.08 and mont["f_mg"] == 1.10


def test_south_climate_used_in_model():
    r = run(climate=SUL, management=Management("reduced"))
    assert r["region"]["temperature_regime"] == "warm_temperate"
    assert r["management_used"]["f_mg"] == 1.05


# ------------------------------------------------------------ biomas e calibração

def test_cerrado_is_calibrated_other_biomes_are_proxy():
    assert biome_calibration("cerrado")["status"] == "calibrated"
    amz = biome_calibration("amazonia")
    assert amz["status"] == "proxy" and amz["k_scale"] == K_SCALE
    assert biome_calibration(None)["status"] == "unknown"


def test_uncalibrated_biome_has_wider_uncertainty_and_warning():
    cer = run(biome="cerrado", n_simulations=1000)
    amz = run(biome="amazonia", n_simulations=1000)
    width = lambda r: (r["uncertainty"]["delta_soc_tC_ha"]["ci_95_upper"]
                       - r["uncertainty"]["delta_soc_tC_ha"]["ci_95_lower"])
    assert width(amz) > width(cer)
    assert any("Amazônia" in w and "calibração" in w for w in amz["warnings"])
    assert not any("sem calibração" in w for w in cer["warnings"])


def test_biome_fit_recovers_cerrado_k_scale():
    """O ajuste genérico por bioma reproduz o K_SCALE do Cerrado com os mesmos dados."""
    from carbon_core.calibration import cerrado
    climate = {"temp": cerrado.TEMP, "precip": cerrado.PRECIP, "pet": cerrado.PET}
    obs = cerrado.load_observations()
    native = np.mean([o["soc_tC_ha"] for o in obs if o["system"] == "CE"])
    row = {"site": "Rio Verde", "soc_0_30_tC_ha": native, "clay_pct": cerrado.CLAY_PCT,
           "native_input_tC_ha": cerrado.SYSTEMS["CE"]["input"], "dpm_rpm": cerrado.SYSTEMS["CE"]["dpm_rpm"]}
    assert cal_biomes.fit_site(row, climate) == pytest.approx(K_SCALE, rel=0.03)


def test_biome_calibration_template_is_empty_and_safe():
    assert cal_biomes.load_sites() == []
    assert cal_biomes.run(write=False, verbose=False) == {}


def test_ecoregion_fallback():
    assert lu.biome_from_ecoregion("Cerrado") == "cerrado"
    assert lu.biome_from_ecoregion("Uruguayan savanna") == "pampa"
    assert lu.biome_from_ecoregion("Tocantins/Pindare moist forests") == "amazonia"
    assert lu.biome_from_ecoregion("Serra do Mar coastal forests") == "mata_atlantica"
    assert lu.biome_from_ecoregion(None) is None


# ------------------------------------------------------------ pastagem, arroz, culturas novas

def test_pasture_degradation_and_recovery_scenario():
    deg = run(crop_type="pasture", management=Management(pasture_condition="severely_degraded"),
              scenario=Management(pasture_condition="improved"))
    assert deg["management_used"]["f_mg"] == 0.70
    assert deg["scenario"]["management"]["f_mg"] == 1.17
    assert deg["scenario"]["additional_tC_ha"] > 0
    nominal = run(crop_type="pasture")
    assert deg["delta_soc_tC_ha"] < nominal["delta_soc_tC_ha"]


def test_pasture_condition_ignored_for_crops():
    r = run(crop_type="soybean", management=Management("no_till", pasture_condition="severely_degraded"))
    assert r["management_used"]["pasture_condition"] == "nominal" and r["management_used"]["f_mg"] == 1.10


def test_paddy_rice_slows_decomposition_and_skips_tillage_factor():
    paddy = run(crop_type="rice_irrigated", management=Management("conventional", cover_crop=True))
    upland = run(crop_type="rice", management=Management("no_till"))
    assert paddy["management_used"]["f_mg"] == 1.0 and paddy["management_used"]["f_i"] == 1.0
    assert paddy["management_used"]["flooded_months"] == 4
    assert paddy["carbon_loss_tC_ha"] < upland["carbon_loss_tC_ha"] + 0.5
    assert any("metano" in w for w in paddy["warnings"])
    # meses alagados: mesmo insumo, menos decomposição
    base = dict(soc_stock=50, clay_pct=40, temp_monthly=CERRADO["temp"], precip_monthly=CERRADO["precip"],
                pet_monthly=CERRADO["pet"], annual_input_tc=3.0)
    dry = rothc.simulate(**base)["delta_soc_first_year"]
    wet = rothc.simulate(**base, flooded=[m in (0, 1, 10, 11) for m in range(12)])["delta_soc_first_year"]
    assert wet > dry


def test_soy_wheat_double_crop_from_yield():
    one = biomass_from_yield("soy_wheat", 3.6)
    two = biomass_from_yield("soy_wheat", 3.6, 3.0)
    assert two["biomass_t_ha"] > one["biomass_t_ha"]
    assert two["inputs"]["total_tC_ha"] > one["inputs"]["total_tC_ha"]


@pytest.mark.parametrize("crop", ["soy_wheat", "ilpf", "eucalyptus", "rice_irrigated"])
def test_new_crops_run(crop):
    r = run(crop_type=crop, n_simulations=200)
    assert np.isfinite(r["delta_soc_tC_ha"]) and r["carbon_input_tC_ha"] > 0


# ------------------------------------------------------------ histórico de uso da terra

def _profile(groups_by_year):
    years = sorted(groups_by_year)
    return {"land_use": {"years": years, "classes": [groups_by_year[y] for y in years]},
            "pasture_vigor": {"years": [], "classes": []}}


def test_land_use_summary():
    hist = {y: 3 for y in range(1985, 2010)}            # floresta
    hist.update({y: 15 for y in range(2010, 2016)})      # pastagem
    hist.update({y: 39 for y in range(2016, 2026)})      # soja
    hist[2012] = 33                                      # um ano de "água" (erro de classificação) herda o anterior
    s = lu.summarize(_profile(hist), "soybean", "amazonia")
    assert [x["group"] for x in s["segments"]] == ["native_forest", "pasture", "annual"]
    assert s["conversion_year"] == 2010 and s["years_since_conversion"] == 16
    assert s["recent_conversion"] and s["matches_crop"]


def _converted(year):
    h = {y: 3 for y in range(1985, year)}
    h.update({y: 39 for y in range(year, 2026)})
    return lu.summarize(_profile(h), "soybean", "amazonia")


def test_more_recent_conversion_loses_more_carbon():
    """Mesmo estoque medido: quanto mais recente a abertura, mais C herdado ainda a decompor."""
    kw = dict(crop_type="soybean", management=Management("conventional"), biome="amazonia")
    r2 = run(land_use=_converted(2023), **kw)
    r10 = run(land_use=_converted(2015), **kw)
    r25 = run(land_use=_converted(2000), **kw)
    assert r2["land_use_history_applied"]
    assert r2["delta_soc_tC_ha"] < r10["delta_soc_tC_ha"] < r25["delta_soc_tC_ha"]
    assert any("convertida" in w for w in r2["warnings"])
    assert not any("convertida" in w for w in r25["warnings"])      # > 20 anos


def test_cropland_before_1985_assumes_old_conversion():
    """Lavoura em toda a série: abertura antes de 1985; perde menos que uma abertura recente."""
    old = {y: 39 for y in range(1985, 2026)}
    kw = dict(crop_type="soybean", management=Management("conventional"), biome="amazonia")
    r_old = run(land_use=lu.summarize(_profile(old), "soybean", "amazonia"), **kw)
    assert r_old["land_use_history_applied"]
    assert run(land_use=_converted(2023), **kw)["delta_soc_tC_ha"] < r_old["delta_soc_tC_ha"] < 0
    assert not any("convertida" in w for w in r_old["warnings"])


def test_native_vegetation_keeps_equilibrium_start():
    native = {y: 4 for y in range(1985, 2026)}
    r = run(land_use=lu.summarize(_profile(native), "generic", "cerrado"), crop_type="generic")
    assert not r["land_use_history_applied"]


def test_history_also_drives_monte_carlo_and_scenario():
    recent = {y: 4 for y in range(1985, 2015)}
    recent.update({y: 39 for y in range(2015, 2026)})
    r = run(land_use=lu.summarize(_profile(recent), "soy_corn", "cerrado"), biome="cerrado",
            scenario=Management("no_till", cover_crop=True), n_simulations=500)
    assert r["uncertainty"]["delta_soc_tC_ha"]["mean"] == pytest.approx(r["delta_soc_tC_ha"], abs=0.6)
    assert r["scenario"]["additional_tC_ha"] > 0


def test_crop_mismatch_warning():
    past = {y: 15 for y in range(1985, 2026)}
    r = run(land_use=lu.summarize(_profile(past), "soybean", "cerrado"), crop_type="soybean")
    assert any("MapBiomas classifica" in w for w in r["warnings"])


# ------------------------------------------------------------ Landsat

def test_landsat_fills_only_missing_months():
    s2 = {"ndvi_mean": 0.6, "dates": ["2024-06-05", "2024-07-10"], "ndvi_values": [0.6, 0.6],
          "metadata": {"months_with_data": 2, "method": "S2"}}
    merged = _merge_landsat(s2, {"2024-06": 0.1, "2024-01": 0.8, "2024-02": 0.8})
    assert merged["metadata"]["landsat_months_added"] == ["2024-01", "2024-02"]
    assert merged["metadata"]["months_with_data"] == 4
    assert merged["ndvi_mean"] == pytest.approx(0.7)
    assert merged["ndvi_sources"][:2] == ["landsat", "landsat"] and merged["dates"][0] == "2024-01-15"
