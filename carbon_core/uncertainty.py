"""
Propagação de incerteza por Monte Carlo, vetorizada.

Em vez de um laço Python por simulação, todas as amostras rodam juntas no
RothC (arrays de tamanho N). 2.000 amostras levam poucos milissegundos.

Desvios-padrão assumidos (relativos, salvo indicação) — revisar/calibrar:
"""
from typing import Dict, Optional

import numpy as np

from . import rothc
from .biomass import ndvi_to_biomass
from .constants import CO2_EQ

UNCERTAINTIES = {
    "ndvi": 0.10,                # erro do NDVI médio (nuvem, mistura de pixels)
    "biomass_model": 0.25,       # NDVI -> biomassa (heurístico, não calibrado)
    "biomass_from_yield": 0.10,  # produtividade informada -> biomassa (IC, umidade)
    "input_model": 0.20,         # IC, R:S, rizodeposição
    "clay_fraction": 0.15,       # SoilGrids
    "temperature_abs_c": 1.0,    # desvio absoluto em °C (não relativo)
    "precipitation": 0.10,
    "soc_stock_soilgrids": 0.25, # SoilGrids 250 m tem erro alto em escala de talhão
    "soc_stock_measured": 0.10,  # análise de laboratório informada pelo usuário
    "decomposition_rate": 0.15,  # taxas do RothC (calibradas no bioma)
    "decomposition_rate_uncalibrated": 0.30,  # bioma sem calibração própria (usa a do Cerrado)
}


def _stats(values: np.ndarray) -> Dict[str, float]:
    mean = float(np.mean(values))
    std = float(np.std(values))
    return {
        "mean": round(mean, 3),
        "std": round(std, 3),
        "ci_95_lower": round(float(np.percentile(values, 2.5)), 3),
        "ci_95_upper": round(float(np.percentile(values, 97.5)), 3),
        "uncertainty_pct": round(std / abs(mean) * 100, 1) if abs(mean) > 1e-9 else None,
    }


def monte_carlo(
    *,
    ndvi_mean: float,
    crop_type: str,
    input_per_biomass: float,
    input_factor: float,
    clay_fraction: float,
    climate: Dict[str, list],
    soc_stock: float,
    soc_measured: bool,
    dpm_rpm: float,
    cover: np.ndarray,
    rate_factor: float,
    scenario: Optional[dict] = None,
    years: int = 20,
    n_simulations: int = 2000,
    random_seed: Optional[int] = 42,
    biomass_fixed: Optional[float] = None,
    phases: Optional[list] = None,
    flooded=None,
    calibrated: bool = True,
) -> Dict[str, Dict[str, float]]:
    """
    input_per_biomass: tC de entrada por t de biomassa aérea (antes do fator de manejo).
    scenario: {"input_factor", "rate_factor", "cover", "flooded"} do manejo alternativo.
    phases: histórico de uso da terra (land_use.build_phases); a última fase é o manejo atual.
    calibrated: False amplia a incerteza das taxas (bioma sem calibração própria).
    """
    rng = np.random.default_rng(random_seed)
    n = n_simulations
    u = UNCERTAINTIES

    if biomass_fixed is not None:
        # produtividade medida: incerteza bem menor que a do NDVI
        biomass = biomass_fixed * np.clip(rng.normal(1.0, u["biomass_from_yield"], n), 0.5, None)
    else:
        ndvi = np.clip(rng.normal(ndvi_mean, abs(ndvi_mean) * u["ndvi"], n), 0.0, 1.0)
        biomass = np.array([ndvi_to_biomass(v, crop_type) for v in ndvi])
        biomass *= np.clip(rng.normal(1.0, u["biomass_model"], n), 0.2, None)
    inputs = biomass * input_per_biomass * np.clip(rng.normal(1.0, u["input_model"], n), 0.2, None)

    clay_pct = np.clip(rng.normal(clay_fraction, clay_fraction * u["clay_fraction"], n), 0.01, 0.95) * 100
    t_off = rng.normal(0.0, u["temperature_abs_c"], n)[:, None]
    p_mul = np.clip(rng.normal(1.0, u["precipitation"], n), 0.3, None)[:, None]
    temp = np.asarray(climate["temp"])[None, :] + t_off
    precip = np.asarray(climate["precip"])[None, :] * p_mul
    pet = np.asarray(climate["pet"])[None, :] * (1.0 + 0.04 * t_off)  # PET cresce ~4%/°C

    soc_sd = u["soc_stock_measured"] if soc_measured else u["soc_stock_soilgrids"]
    soc = np.clip(rng.normal(soc_stock, soc_stock * soc_sd, n), 5.0, None)
    rate_sd = u["decomposition_rate"] if calibrated else u["decomposition_rate_uncalibrated"]
    rate_mul = np.clip(rng.normal(1.0, rate_sd, n), 0.3, None)

    base_input = inputs * input_factor
    init_shape = None
    if phases:
        sample_phases = [dict(ph, rate_factor=ph["rate_factor"] * rate_mul) for ph in phases]
        sample_phases[-1]["input"] = base_input
        init_shape = rothc.history_pools(soc, clay_pct, temp, precip, pet, sample_phases)
    base = rothc.simulate(
        soc, clay_pct, temp, precip, pet, base_input,
        dpm_rpm_ratio=dpm_rpm, cover_monthly=cover,
        rate_factor=rate_factor * rate_mul, years=years,
        init_shape=init_shape, flooded=flooded,
    )
    delta = base["delta_soc_first_year"]

    out = {
        "biomass_t_ha": _stats(biomass),
        "carbon_input_tC_ha": _stats(base_input),
        "carbon_loss_tC_ha": _stats(base["respiration_first_year"]),
        "delta_soc_tC_ha": _stats(delta),
        "co2e_t_ha": _stats(delta * CO2_EQ),
        "soc_stock_initial_tC_ha": _stats(soc),
    }

    if scenario:
        scen = rothc.simulate(
            soc, clay_pct, temp, precip, pet, inputs * scenario["input_factor"],
            dpm_rpm_ratio=dpm_rpm, cover_monthly=scenario["cover"],
            rate_factor=scenario["rate_factor"] * rate_mul,
            init_rate_factor=rate_factor * rate_mul, init_cover_monthly=cover,
            init_annual_input_tc=base_input, init_flooded=flooded,
            init_shape=init_shape, flooded=scenario.get("flooded"),
            years=years,
        )
        additional = scen["soc_trajectory"][:, -1] - base["soc_trajectory"][:, -1]
        out["scenario_additional_tC_ha"] = _stats(additional)
        out["scenario_additional_tCO2e_ha_yr"] = _stats(additional * CO2_EQ / years)

    return out
