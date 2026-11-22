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

from . import rothc, land_use as lu
from .biomass import ndvi_to_biomass
from .climate import build_monthly_climate, annual_summary
from .constants import CO2_EQ
from .management import (Management, get_crop, management_factors, carbon_inputs, biomass_from_yield,
                         CALIBRATION, TEMP_REGIMES, PASTURE_LABELS)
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
MODEL_NAME = ("RothC-26.3 (mensal, 0-30 cm) calibrado no Cerrado + fatores de manejo IPCC 2019 por regime "
              "climático + histórico de uso da terra (MapBiomas)")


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
    biome: Optional[str] = None,
    elevation_m: Optional[float] = None,
    land_use: Optional[dict] = None,
) -> dict:
    """
    Calcula o balanço anual de C no solo.

    - biome: bioma (IBGE) — escolhe a calibração; sem calibração própria usa a do Cerrado
    - elevation_m: altitude (regime tropical de altitude do IPCC)
    - land_use: resumo do histórico MapBiomas (land_use.summarize) — define o estado inicial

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
    regime_kw = dict(mean_temp_c=annual["temperature"], annual_pet_mm=annual["pet"],
                     elevation_m=elevation_m, biome=biome)
    mf = management_factors(management, crop, annual["precipitation"], **regime_kw)
    cal = mf["calibration"]
    total_input = inputs["total_tC_ha"] * mf["input_factor"]
    cover = rothc.soil_cover_vector(mf["months_covered"])
    clay_pct = clay_fraction * 100.0

    phases = lu.build_phases(land_use, biome, {
        "input": total_input, "dpm_rpm": crop.dpm_rpm, "cover": cover,
        "rate_factor": mf["rate_factor"], "flooded": mf["flooded"],
    }, cal["k_scale"])
    init_shape = (rothc.history_pools(soc_stock, clay_pct, climate["temp"], climate["precip"], climate["pet"], phases)
                  if phases else None)

    base = rothc.simulate(
        soc_stock, clay_pct, climate["temp"], climate["precip"], climate["pet"], total_input,
        dpm_rpm_ratio=crop.dpm_rpm, cover_monthly=cover, rate_factor=mf["rate_factor"], years=years,
        init_shape=init_shape, flooded=mf["flooded"],
    )
    delta = float(base["delta_soc_first_year"])
    traj_base = base["soc_trajectory"]

    result = {
        "model": MODEL_NAME,
        "calibration": {**{k: v for k, v in CALIBRATION.items() if k != "biomes"}, "biome": cal},
        "region": {
            "biome": biome,
            "biome_label": cal["biome_label"],
            "calibration_status": cal["status"],
            "temperature_regime": mf["temperature_regime"],
            "temperature_regime_label": TEMP_REGIMES[mf["temperature_regime"]],
            "moisture_regime": mf["climate_zone"],
            "elevation_m": elevation_m,
        },
        "land_use_history_applied": bool(phases),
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
            "temperature_regime": mf["temperature_regime"],
            "input_level": mf["input_level"],
            "f_mg": mf["f_mg"],
            "f_i": mf["f_i"],
            "months_covered": mf["months_covered"],
            "flooded_months": sum(mf["flooded"]) if mf["flooded"] else 0,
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
        sf = management_factors(scenario, crop, annual["precipitation"], **regime_kw)
        scen_cover = rothc.soil_cover_vector(sf["months_covered"])
        scen = rothc.simulate(
            soc_stock, clay_pct, climate["temp"], climate["precip"], climate["pet"],
            inputs["total_tC_ha"] * sf["input_factor"],
            dpm_rpm_ratio=crop.dpm_rpm, cover_monthly=scen_cover, rate_factor=sf["rate_factor"],
            init_rate_factor=mf["rate_factor"], init_cover_monthly=cover,
            init_annual_input_tc=total_input, init_flooded=mf["flooded"],
            init_shape=init_shape, flooded=sf["flooded"], years=years,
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
        scen_cfg = {"input_factor": sf["input_factor"], "rate_factor": sf["rate_factor"], "cover": scen_cover,
                    "flooded": sf["flooded"]}

    if n_simulations:
        result["uncertainty"] = monte_carlo(
            ndvi_mean=ndvi_mean, crop_type=crop_type,
            input_per_biomass=(inputs["total_tC_ha"] / biomass) if biomass > 0 else 0.0,
            input_factor=mf["input_factor"], clay_fraction=clay_fraction, climate=climate,
            soc_stock=soc_stock, soc_measured=soc_measured, dpm_rpm=crop.dpm_rpm,
            cover=cover, rate_factor=mf["rate_factor"], scenario=scen_cfg, years=years,
            n_simulations=n_simulations,
            biomass_fixed=biomass if biomass_source == "yield" else None,
            phases=phases, flooded=mf["flooded"], calibrated=cal["status"] == "calibrated",
        )

    warnings = []
    if cal["status"] != "calibrated":
        warnings.append(
            (f"Bioma {cal['biome_label']}: ainda sem calibração com experimentos locais de longa duração. "
             if biome else "Bioma não identificado (área fora do Brasil ou serviço indisponível). ")
            + "O modelo usa a calibração do Cerrado (as taxas já respondem ao clima local) e a margem de erro "
            "foi ampliada. Informe o laudo de solo para reduzir a incerteza."
        )
    if crop.paddy:
        warnings.append("Arroz irrigado: decomposição reduzida nos 4 meses de lâmina d'água (nov a fev). "
                        "Emissões de metano do alagamento NÃO estão incluídas neste balanço de carbono do solo.")
    if land_use:
        if land_use.get("recent_conversion"):
            warnings.append(
                f"Área convertida de vegetação nativa em {land_use['conversion_year']} (MapBiomas). O solo ainda "
                "pode estar perdendo o carbono herdado da vegetação; o modelo simula esse histórico."
            )
        if not land_use.get("matches_crop"):
            warnings.append(
                f"O MapBiomas classifica a área como \"{land_use['current_class_label']}\" no último ano, diferente "
                "da cultura escolhida. Confira a cultura e o polígono."
            )
        if crop.grassland and land_use.get("pasture_vigor_last") == 1 and management.pasture_condition == "nominal":
            warnings.append("O MapBiomas indica pastagem com vigor BAIXO. Se estiver degradada, escolha essa "
                            "condição no manejo — o resultado muda bastante.")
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


def _merge_landsat(ndvi_data: dict, landsat_months: dict) -> dict:
    """Preenche meses sem Sentinel-2 com o NDVI mensal do Landsat 8/9 e recalcula a média."""
    dates, values = list(ndvi_data["dates"]), list(ndvi_data["ndvi_values"])
    sources = ["sentinel2"] * len(dates)
    by_month = {}
    for d, v in zip(dates, values):
        by_month.setdefault(str(d)[:7], []).append(v)
    added = []
    for month, v in landsat_months.items():
        if month not in by_month:
            by_month[month] = [v]
            dates.append(f"{month}-15")
            values.append(v)
            sources.append("landsat")
            added.append(month)
    if not added:
        return {**ndvi_data, "ndvi_sources": sources}
    order = sorted(range(len(dates)), key=lambda i: dates[i])
    month_means = [float(np.mean(v)) for v in by_month.values()]
    meta = dict(ndvi_data.get("metadata", {}))
    meta.update({"months_with_data": len(by_month), "landsat_months_added": sorted(added),
                 "method": meta.get("method", "") + " + Landsat 8/9 nos meses sem Sentinel-2"})
    return {
        **ndvi_data,
        "ndvi_mean": round(float(np.mean(month_means)), 3),
        "dates": [dates[i] for i in order],
        "ndvi_values": [values[i] for i in order],
        "ndvi_sources": [sources[i] for i in order],
        "metadata": meta,
    }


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
    Busca os dados e roda o modelo. Fontes (em paralelo):
      - NDVI: Sentinel-2 (Copernicus) + Landsat 8/9 nos meses nublados
      - solo: MapBiomas Solo (carbono e argila 0-30 cm, 30 m); SoilGrids fora do Brasil
      - histórico de uso da terra: MapBiomas Coleção 11 (1985-2025)
      - bioma: IBGE (ecorregião RESOLVE se o IBGE não responder)
      - clima mensal: TerraClimate
    Valores informados pelo usuário têm prioridade sobre os automáticos.
    Falhas nas fontes automáticas viram avisos explícitos (nunca silenciosos).
    """
    # import tardio: o modelo funciona (e é testável) sem Earth Engine / Sentinel instalados
    from concurrent.futures import ThreadPoolExecutor
    from .data_sources import (fetch_ndvi_from_sentinel2, get_soil_properties, get_monthly_climate,
                               get_site_profile, get_landsat_monthly_ndvi, get_ibge_biome)

    warnings = []
    soc_measured = soc_stock is not None or bool(soil_lab)   # dado de campo / laboratório
    need_climate = temperature is None or precipitation is None

    try:  # inicializa o Earth Engine uma vez, antes das chamadas paralelas
        from .data_sources.soil_gee import _initialize_ee
        _initialize_ee()
    except Exception as e:
        logger.warning("Earth Engine: %s", e)

    with ThreadPoolExecutor(max_workers=5) as pool:
        f_ndvi = pool.submit(
            fetch_ndvi_from_sentinel2, latitude=latitude, longitude=longitude, start_date=start_date,
            end_date=end_date, client_id=client_id, client_secret=client_secret,
            buffer_size=buffer_size, max_cloud_coverage=max_cloud_coverage)
        f_profile = pool.submit(get_site_profile, latitude, longitude)
        f_biome = pool.submit(get_ibge_biome, latitude, longitude)
        f_climate = pool.submit(get_monthly_climate, latitude, longitude, start_date, end_date) if need_climate else None
        f_landsat = pool.submit(get_landsat_monthly_ndvi, latitude, longitude, start_date, end_date, buffer_size)

        profile = None
        try:
            profile = f_profile.result()
        except Exception as e:
            warnings.append(f"MapBiomas indisponível: {_short_error(e)}. Sem histórico de uso da terra; "
                            "solo pelo SoilGrids.")

        biome, biome_source = None, None
        try:
            biome, biome_source = f_biome.result(), "ibge"
        except Exception as e:
            logger.warning("IBGE indisponível: %s", e)
        if biome is None and profile and profile.get("ecoregion"):
            biome = lu.biome_from_ecoregion(profile["ecoregion"])
            biome_source = "ecorregiao_resolve" if biome else None

        ndvi_data = f_ndvi.result()
        meta = ndvi_data.get("metadata", {})
        sentinel_months = meta.get("months_with_data", 0) if meta.get("source") != "sentinel_hub_single_mosaic" else 0
        landsat_months = {}
        if sentinel_months < 10:
            try:
                landsat_months = f_landsat.result()
            except Exception as e:
                logger.warning("Landsat indisponível: %s", e)
        else:
            f_landsat.cancel()

        monthly, climate_period = None, None
        if f_climate is not None:
            try:
                monthly = f_climate.result()
                climate_period = monthly.get("period")
            except Exception as e:
                warnings.append(f"Clima (TerraClimate) indisponível: {_short_error(e)}. Usando clima padrão "
                                "(22 °C, 1200 mm) para o que não foi informado.")

    if landsat_months and meta.get("source") != "sentinel_hub_single_mosaic":
        ndvi_data = _merge_landsat(ndvi_data, landsat_months)
        meta = ndvi_data["metadata"]
    elif landsat_months:
        # Sentinel só conseguiu uma imagem: a série mensal do Landsat é melhor
        ndvi_data = _merge_landsat({**ndvi_data, "dates": [], "ndvi_values": []}, landsat_months)
        meta = ndvi_data["metadata"]
        meta["source"] = "landsat_monthly"

    added = meta.get("landsat_months_added") or []
    if meta.get("source") == "sentinel_hub_single_mosaic":
        warnings.append("Série temporal de NDVI indisponível; usada uma única imagem (a menos nublada) do período, "
                        "o que pode distorcer a biomassa estimada.")
    elif meta.get("months_with_data", 12) < 6:
        warnings.append(f"Apenas {meta.get('months_with_data')} meses com imagens sem nuvem no período (Sentinel-2 "
                        "+ Landsat); o NDVI médio pode não representar o ano todo.")

    # ---- Solo: MapBiomas Solo (Brasil) -> SoilGrids (fallback) ----
    soil_source = "manual"
    need_soc_from_grid = soc_stock is None and not soil_lab
    mb_series = (profile or {}).get("soc", {}).get("values_tC_ha") or []
    mb_soc = float(mb_series[-1]) if mb_series and mb_series[-1] and mb_series[-1] > 1.0 else None
    # sem carbono no último ano = área sem solo mapeado (urbana, água): não usa a argila também
    mb_clay = (profile or {}).get("clay_fraction") if mb_soc else None
    if clay_fraction is None and mb_clay:
        clay_fraction, soil_source = mb_clay, "mapbiomas_solo"
    if need_soc_from_grid and mb_soc:
        soc_stock, soil_source = mb_soc, "mapbiomas_solo"
    if clay_fraction is None or (need_soc_from_grid and soc_stock is None):
        try:
            soil = get_soil_properties(latitude, longitude)
            soil_source = soil["source"] if soil_source == "manual" else soil_source + "+soilgrids"
            if clay_fraction is None:
                clay_fraction = soil["clay_fraction"]
            if need_soc_from_grid and soc_stock is None:
                soc_stock = soil["soc_stock_tC_ha"]
        except Exception as e:
            soil_source = "default"
            missing = [n for n, v in (("argila", clay_fraction), ("estoque de carbono", soc_stock if need_soc_from_grid else 1)) if v is None]
            warnings.append(f"Solo (MapBiomas/SoilGrids) indisponível: {_short_error(e)}. Usando valor padrão para "
                            f"{' e '.join(missing)}; informe nos parâmetros avançados para um resultado confiável.")
            clay_fraction = DEFAULT_CLAY if clay_fraction is None else clay_fraction
            if need_soc_from_grid and soc_stock is None:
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

    climate = build_monthly_climate(temperature, precipitation, monthly=monthly, latitude=latitude)
    land_use = lu.summarize(profile, crop_type, biome) if profile else None

    result = calculate_annual_carbon_balance(
        ndvi_mean=ndvi_data["ndvi_mean"], clay_fraction=clay_fraction, crop_type=crop_type,
        soc_stock=soc_stock, soc_measured=soc_measured,
        climate=climate, management=management, scenario=scenario, years=years,
        latitude=latitude, n_simulations=n_simulations,
        yield_main_t=yield_main_t, yield_second_t=yield_second_t,
        biome=biome, elevation_m=(profile or {}).get("elevation_m"), land_use=land_use,
    )

    annual = annual_summary(climate)
    result["warnings"] = warnings + result["warnings"]
    result["ndvi_metadata"] = ndvi_data["metadata"]
    result["ndvi_mean"] = ndvi_data["ndvi_mean"]
    result["ndvi_timeseries"] = {"dates": ndvi_data["dates"], "values": ndvi_data["ndvi_values"],
                                 "sources": ndvi_data.get("ndvi_sources")}
    result["clay_fraction_used"] = clay_fraction
    result["temperature_used"] = annual["temperature"]
    result["precipitation_used"] = annual["precipitation"]
    result["crop_type_used"] = crop_type
    result["land_use"] = land_use
    result["soc_history"] = lu.soc_trend(profile) if profile else None
    result["region"]["biome_source"] = biome_source
    result["region"]["ecoregion"] = (profile or {}).get("ecoregion")
    result["data_sources"] = {
        "soil": soil_source,
        "soc_stock": "manual" if soil_lab is None and soc_measured else ("lab" if lab_info else soil_source),
        "soil_lab": lab_info,
        "biomass": result.get("biomass_source"),
        "ndvi": "sentinel2+landsat" if added else ("landsat" if meta.get("source") == "landsat_monthly" else "sentinel2"),
        "climate": climate["source"],
        "climate_period": climate_period,
        "land_use": "mapbiomas_c11" if land_use else None,
        "biome": biome_source,
    }
    return result
