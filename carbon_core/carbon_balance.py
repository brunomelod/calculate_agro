"""
Balanço de carbono no solo (0-30 cm) — modelo para o Brasil.

Fluxo:
  NDVI (Sentinel-2) -> biomassa aérea -> entrada de C (resíduo + raiz + rizodeposição)
  × fator de insumos (IPCC F_I)  ->  RothC-26.3 mensal a partir do estoque observado
  (SoilGrids ou laboratório), com clima mensal (TerraClimate) e preparo do solo
  (IPCC F_MG como multiplicador de taxa)  ->  ΔSOC do 1º ano e trajetória de N anos.

Opcionalmente compara com um manejo alternativo (cenário) a partir do mesmo
estado inicial: a diferença é o carbono adicional atribuível à mudança.
"""
import logging
from typing import Optional

import numpy as np

from . import rothc
from .biomass import ndvi_to_biomass
from .climate import build_monthly_climate, annual_summary
from .constants import CO2_EQ
from .management import Management, get_crop, management_factors, carbon_inputs, biomass_from_yield, CALIBRATION
from .soil_lab import soc_stock_from_lab, estimate_bulk_density
from .uncertainty import monte_carlo

DEFAULT_SOC_STOCK = 45.0     # tC/ha 0-30 cm — usado só se SoilGrids falhar
DEFAULT_CLAY = 0.35
# Capacidade de saturação de C da fração argila em Latossolos do Cerrado:
# 32,5 g C/kg de argila (citado por Corbeels et al., 2016, ref. 26)
SATURATION_G_C_PER_KG_CLAY = 32.5
# A saturação vale para o C associado aos minerais (fração estável). Em Latossolos
# do Cerrado essa fração é ~2/3 a 3/4 do C total; o restante é matéria orgânica
# particulada. Capacidade total ≈ capacidade da fração estável / 0,75.
STABLE_FRACTION_OF_TOTAL = 0.75
logger = logging.getLogger("carbon_core")
MODEL_NAME = "RothC-26.3 (mensal, 0-30 cm) calibrado para o Cerrado + fatores de manejo IPCC 2019 (tropical)"


def _short_error(e: Exception) -> str:
    """Mensagem curta para o usuário (sem caminhos de arquivo); detalhes vão para o log."""
    msg = str(e)
    logger.warning("Fonte de dados falhou: %s", msg)
    if "Service Account" in msg or "earthengine authenticate" in msg or "Earth Engine" in msg:
        return "Google Earth Engine não está configurado no servidor"
    if "sem dados" in msg:
        return "sem dados para este ponto"
    return msg.splitlines()[0][:160]


def _r(x, d=3):
    return round(float(x), d)


def calculate_annual_carbon_balance(
    ndvi_mean: float,
    clay_fraction: float,
    temperature: Optional[float] = None,
    precipitation: Optional[float] = None,
    crop_type: str = "generic",
    *,
    soc_stock: float = DEFAULT_SOC_STOCK,
    soc_measured: bool = False,
    climate: Optional[dict] = None,
    management: Optional[Management] = None,
    scenario: Optional[Management] = None,
    years: int = 20,
    latitude: float = -15.0,
    n_simulations: int = 2000,
    yield_main_t: Optional[float] = None,
    yield_second_t: Optional[float] = None,
) -> dict:
    """
    Calcula o balanço anual de C no solo.

    - climate: dict mensal {"temp","precip","pet"} (TerraClimate). Se ausente,
      é montado a partir de temperature/precipitation anuais.
    - soc_stock: estoque inicial de C orgânico 0-30 cm (tC/ha).
    - management / scenario: manejo atual e manejo alternativo (opcional).
    - yield_main_t / yield_second_t: produtividade colhida (t/ha). Quando
      informada, substitui a estimativa de biomassa pelo NDVI.
    """
    crop = get_crop(crop_type)
    management = (management or Management()).normalized(crop)
    if climate is None or "temp" not in climate:
        climate = build_monthly_climate(temperature, precipitation, latitude=latitude)
    annual = annual_summary(climate)

    if yield_main_t and crop.has_yield:
        yb = biomass_from_yield(crop_type, yield_main_t, yield_second_t)
        biomass, inputs, biomass_source = yb["biomass_t_ha"], yb["inputs"], "yield"
    else:
        biomass = ndvi_to_biomass(ndvi_mean, crop_type=crop_type)
        inputs = carbon_inputs(biomass, crop)
        biomass_source = "ndvi"
    mf = management_factors(management, crop, annual["precipitation"])
    total_input = inputs["total_tC_ha"] * mf["input_factor"]
    cover = rothc.soil_cover_vector(mf["months_covered"])
    clay_pct = clay_fraction * 100.0

    base = rothc.simulate(
        soc_stock, clay_pct, climate["temp"], climate["precip"], climate["pet"], total_input,
        dpm_rpm_ratio=crop.dpm_rpm, cover_monthly=cover, rate_factor=mf["rate_factor"], years=years,
    )
    delta = float(base["delta_soc_first_year"])
    traj_base = base["soc_trajectory"]

    result = {
        "model": MODEL_NAME,
        "calibration": CALIBRATION,
        "biomass_t_ha": _r(biomass),
        "biomass_source": biomass_source,
        "carbon_input_tC_ha": _r(total_input),
        "input_breakdown": {
            "residue_tC_ha": _r(inputs["residue_tC_ha"] * mf["input_factor"]),
            "root_tC_ha": _r(inputs["root_tC_ha"] * mf["input_factor"]),
            "rhizodeposition_tC_ha": _r(inputs["rhizodeposition_tC_ha"] * mf["input_factor"]),
            "management_input_factor": mf["input_factor"],
        },
        "carbon_loss_tC_ha": _r(base["respiration_first_year"]),
        "delta_soc_tC_ha": _r(delta),
        "co2e_t_ha": _r(delta * CO2_EQ),
        "soc_stock_initial_tC_ha": _r(soc_stock, 1),
        "soc_stock_change_pct_yr": _r(delta / soc_stock * 100, 2) if soc_stock else None,
        "management_used": {
            **management.to_dict(),
            "climate_zone": mf["climate_zone"],
            "input_level": mf["input_level"],
            "f_mg": mf["f_mg"],
            "f_i": mf["f_i"],
            "months_covered": mf["months_covered"],
        },
        "climate_monthly": climate,
        "trajectory": {
            "years": list(range(years + 1)),
            "baseline_tC_ha": [_r(v, 2) for v in traj_base],
        },
    }

    scen_cfg = None
    if scenario is not None:
        scenario = scenario.normalized(crop)
        sf = management_factors(scenario, crop, annual["precipitation"])
        scen_cover = rothc.soil_cover_vector(sf["months_covered"])
        scen = rothc.simulate(
            soc_stock, clay_pct, climate["temp"], climate["precip"], climate["pet"],
            inputs["total_tC_ha"] * sf["input_factor"],
            dpm_rpm_ratio=crop.dpm_rpm, cover_monthly=scen_cover, rate_factor=sf["rate_factor"],
            init_rate_factor=mf["rate_factor"], init_cover_monthly=cover, years=years,
        )
        traj_scen = scen["soc_trajectory"]
        additional = float(traj_scen[-1] - traj_base[-1])
        result["trajectory"]["scenario_tC_ha"] = [_r(v, 2) for v in traj_scen]
        result["scenario"] = {
            "management": {**scenario.to_dict(), "f_mg": sf["f_mg"], "f_i": sf["f_i"],
                           "input_level": sf["input_level"], "months_covered": sf["months_covered"]},
            "years": years,
            "additional_tC_ha": _r(additional),
            "additional_tCO2e_ha": _r(additional * CO2_EQ),
            "additional_tCO2e_ha_yr": _r(additional * CO2_EQ / years),
            "scenario_delta_soc_first_year_tC_ha": _r(scen["delta_soc_first_year"]),
        }
        scen_cfg = {"input_factor": sf["input_factor"], "rate_factor": sf["rate_factor"], "cover": scen_cover}

    if n_simulations:
        result["uncertainty"] = monte_carlo(
            ndvi_mean=ndvi_mean, crop_type=crop_type,
            input_per_biomass=(inputs["total_tC_ha"] / biomass) if biomass > 0 else 0.0,
            input_factor=mf["input_factor"], clay_fraction=clay_fraction, climate=climate,
            soc_stock=soc_stock, soc_measured=soc_measured, dpm_rpm=crop.dpm_rpm,
            cover=cover, rate_factor=mf["rate_factor"], scenario=scen_cfg, years=years,
            n_simulations=n_simulations,
            biomass_fixed=biomass if biomass_source == "yield" else None,
        )

    warnings = []
    if soc_stock and abs(delta) / soc_stock > 0.03:
        warnings.append(
            f"Variação de {delta / soc_stock * 100:+.1f}% do estoque em um ano é alta. "
            + ("A entrada de carbono estimada pelo satélite pode estar fora da realidade do talhão, ou o solo "
               if biomass_source == "ndvi" else "Pode indicar que o solo ")
            + "não está em equilíbrio com o manejo (ex.: mudança recente de uso ou de manejo)."
            + (" Informe a produtividade e o laudo de solo para maior precisão."
               if biomass_source == "ndvi" or not soc_measured else "")
            + (" Sem clima mensal (Earth Engine), a seca não é considerada e a decomposição tende a ser superestimada."
               if climate.get("source") in ("manual", "default") else "")
        )
    capacity = (SATURATION_G_C_PER_KG_CLAY * clay_fraction * estimate_bulk_density(clay_fraction)
                * rothc.DEFAULT_DEPTH_CM * 0.1) / STABLE_FRACTION_OF_TOTAL
    result["soc_saturation_capacity_tC_ha"] = _r(capacity, 1)
    if soc_stock >= 0.9 * capacity and (delta > 0 or scenario is not None):
        warnings.append(
            f"O estoque atual ({soc_stock:.0f} tC/ha) já está próximo ou acima da capacidade estimada de saturação "
            f"do solo (~{capacity:.0f} tC/ha para {clay_fraction * 100:.0f}% de argila). Na prática, ganhos adicionais "
            "tendem a ser menores do que o modelo projeta."
        )
    result["warnings"] = warnings
    return result


def calculate_annual_carbon_balance_from_location(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    client_id: str,
    client_secret: str,
    crop_type: str = "generic",
    clay_fraction: Optional[float] = None,
    temperature: Optional[float] = None,
    precipitation: Optional[float] = None,
    buffer_size: float = 0.01,
    max_cloud_coverage: int = 20,
    *,
    soc_stock: Optional[float] = None,
    management: Optional[Management] = None,
    scenario: Optional[Management] = None,
    years: int = 20,
    n_simulations: int = 2000,
    yield_main_t: Optional[float] = None,
    yield_second_t: Optional[float] = None,
    soil_lab: Optional[dict] = None,
) -> dict:
    """
    Busca os dados (Sentinel-2, SoilGrids, TerraClimate) e roda o modelo.
    Valores informados pelo usuário têm prioridade sobre os automáticos.
    Falhas nas fontes automáticas viram avisos explícitos (nunca silenciosos).
    """
    # import tardio: o modelo funciona (e é testável) sem Earth Engine / Sentinel instalados
    from .data_sources import fetch_ndvi_from_sentinel2, get_soil_properties, get_monthly_climate

    warnings = []
    soc_measured = soc_stock is not None or bool(soil_lab)   # dado de campo / laboratório

    ndvi_data = fetch_ndvi_from_sentinel2(
        latitude=latitude, longitude=longitude, start_date=start_date, end_date=end_date,
        client_id=client_id, client_secret=client_secret,
        buffer_size=buffer_size, max_cloud_coverage=max_cloud_coverage,
    )

    meta = ndvi_data.get("metadata", {})
    if meta.get("source") == "sentinel_hub_single_mosaic":
        warnings.append("Série temporal de NDVI indisponível; usada uma única imagem (a menos nublada) do período, "
                        "o que pode distorcer a biomassa estimada.")
    elif meta.get("months_with_data", 12) < 6:
        warnings.append(f"Apenas {meta.get('months_with_data')} meses com imagens sem nuvem no período; "
                        "o NDVI médio pode não representar o ano todo.")

    soil_source = "manual"
    need_soc_from_grid = soc_stock is None and not soil_lab
    if clay_fraction is None or need_soc_from_grid:
        try:
            soil = get_soil_properties(latitude, longitude)
            soil_source = soil["source"]
            if clay_fraction is None:
                clay_fraction = soil["clay_fraction"]
            if need_soc_from_grid:
                soc_stock = soil["soc_stock_tC_ha"]
        except Exception as e:
            soil_source = "default"
            missing = [n for n, v in (("argila", clay_fraction), ("estoque de carbono", None if need_soc_from_grid else 1)) if v is None]
            warnings.append(f"Solo (SoilGrids) indisponível: {_short_error(e)}. Usando valor padrão para "
                            f"{' e '.join(missing)}; informe nos parâmetros avançados para um resultado confiável.")
            clay_fraction = DEFAULT_CLAY if clay_fraction is None else clay_fraction
            if need_soc_from_grid:
                soc_stock = DEFAULT_SOC_STOCK

    lab_info = None
    if soc_stock is None and soil_lab:
        lab_info = soc_stock_from_lab(
            soil_lab["value"], soil_lab["unit"], soil_lab.get("depth_cm", 20.0),
            soil_lab.get("bulk_density"), clay_fraction,
        )
        soc_stock = lab_info["soc_stock_tC_ha"]
        if lab_info["bulk_density_estimated"]:
            warnings.append(f"Densidade do solo estimada pela argila ({lab_info['bulk_density']} g/cm³). "
                            "Informe a densidade medida para um estoque mais preciso.")

    monthly = None
    climate_period = None
    if temperature is None or precipitation is None:
        try:
            monthly = get_monthly_climate(latitude, longitude, start_date, end_date)
            climate_period = monthly.get("period")
        except Exception as e:
            warnings.append(f"Clima (TerraClimate) indisponível: {_short_error(e)}. Usando clima padrão "
                            "(22 °C, 1200 mm) para o que não foi informado.")
    climate = build_monthly_climate(temperature, precipitation, monthly=monthly, latitude=latitude)

    result = calculate_annual_carbon_balance(
        ndvi_mean=ndvi_data["ndvi_mean"], clay_fraction=clay_fraction, crop_type=crop_type,
        soc_stock=soc_stock, soc_measured=soc_measured,
        climate=climate, management=management, scenario=scenario, years=years,
        latitude=latitude, n_simulations=n_simulations,
        yield_main_t=yield_main_t, yield_second_t=yield_second_t,
    )

    annual = annual_summary(climate)
    result["warnings"] = warnings + result["warnings"]
    result["ndvi_metadata"] = ndvi_data["metadata"]
    result["ndvi_mean"] = ndvi_data["ndvi_mean"]
    result["ndvi_timeseries"] = {"dates": ndvi_data["dates"], "values": ndvi_data["ndvi_values"]}
    result["clay_fraction_used"] = clay_fraction
    result["temperature_used"] = annual["temperature"]
    result["precipitation_used"] = annual["precipitation"]
    result["crop_type_used"] = crop_type
    result["data_sources"] = {
        "soil": soil_source,
        "soc_stock": "manual" if soil_lab is None and soc_measured else ("lab" if lab_info else soil_source),
        "soil_lab": lab_info,
        "biomass": result.get("biomass_source"),
        "climate": climate["source"],
        "climate_period": climate_period,
    }
    return result
