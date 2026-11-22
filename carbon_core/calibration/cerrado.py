"""
Calibração do RothC para o Cerrado com dados de campo publicados.

Fonte: Corbeels et al. (2016) "Evidence of limited carbon sequestration in
soils under no-tillage systems in the Cerrado of Brazil", Sci. Rep. 6:21450.
Rio Verde e Montividiu (GO): Latossolo Vermelho-Amarelo, ~1600 mm/ano com seca
de maio a setembro, temperatura média mensal de 20 a 25 °C.

Histórico usado (descrito no artigo):
  Cerrado nativo (entrada 4,3 tC/ha/ano, em equilíbrio)
  -> preparo convencional, 1 safra/ano (entrada 1,5 tC/ha/ano)
  -> plantio direto, soja + 2ª safra/cobertura (entrada 5,3 tC/ha/ano)

O que é AJUSTADO (1 parâmetro, 1 alvo):
  K_SCALE, multiplicador das taxas de decomposição do RothC, para que o
  Cerrado nativo fique em equilíbrio com o estoque medido (média 2003/2011).
  Os efeitos de preparo continuam os do IPCC 2019 (tropical úmido).

Testado (diagnóstico): ajustar também um fator próprio para o preparo
convencional, usando o talhão com 25 anos de CT, resultou em CT decompondo
MAIS DEVAGAR que o plantio direto (fisicamente incoerente) -> descartado.
A diferença provavelmente vem da entrada de C do CT estimada no artigo.

O que é VALIDADO (não entra no ajuste):
  - 14 talhões em plantio direto com 1 a 21 anos (amostragens 2003 e 2011)

Limitações (documentadas no relatório):
  - clima: TerraClimate 1991-2011 nas coordenadas do artigo (cache em data/);
    sem o cache, usa um clima reconstruído a partir da descrição do artigo;
  - argila por talhão não informada no texto; usada a argila SoilGrids dos
    dois locais (~38%), coerente com argila+silte de 55-73% do artigo;
  - anos de preparo convencional antes do plantio direto variam (≥ 7 anos);
    usado 10 anos, com análise de sensibilidade;
  - estoques em 0-40 cm (o app trabalha em 0-30 cm); o fator é de taxa, então
    é aplicado igualmente.

Uso:  python -m carbon_core.calibration.cerrado --fetch  (baixa clima/solo via Earth Engine, grava cache)
      python -m carbon_core.calibration.cerrado          (calibra, imprime relatório e grava params.json)
"""
import csv
import json
from datetime import date
from pathlib import Path

import numpy as np

from .. import rothc
from ..climate import thornthwaite_pet
from ..management import F_TILLAGE

HERE = Path(__file__).parent
DATA = HERE / "data" / "corbeels2016_rio_verde.csv"
PARAMS = HERE / "params.json"

# O artigo mede 0-40 cm; o app trabalha em 0-30 cm (padrão IPCC). Os estoques
# observados são convertidos para 0-30 cm pela fração típica de Latossolos do
# Cerrado (o C diminui com a profundidade). Sensibilidade testada em 0,75-0,83.
OBS_DEPTH_CM = 40.0
DEPTH_CM = 30.0
FRACTION_0_30_OF_0_40 = 0.79
LATITUDE = -17.6

# Coordenadas do artigo
SITES = {"Rio Verde": (-17.783, -51.917), "Montividiu": (-17.400, -51.233)}
CLIMATE_PERIOD = ("1991-01-01", "2011-12-31")   # período do estudo (PD desde 1990; última amostragem 2011)
SITE_DATA = HERE / "data" / "terraclimate_soilgrids_rio_verde_montividiu.json"

# Clima mensal reconstruído da descrição do artigo (usado só se não houver o cache do TerraClimate)
_TEMP_DESC = np.array([24.5, 24.6, 24.4, 23.8, 22.0, 20.6, 20.7, 22.8, 24.6, 25.0, 24.6, 24.3])
_P = np.array([290, 230, 220, 110, 40, 12, 8, 18, 60, 140, 220, 280], dtype=float)


def fetch_site_data():
    """Baixa clima (TerraClimate 1991-2011) e argila (SoilGrids) dos dois locais e grava o cache."""
    from ..data_sources import get_monthly_climate, get_soil_properties
    out = {"period": CLIMATE_PERIOD, "sites": {}}
    for name, (lat, lon) in SITES.items():
        c = get_monthly_climate(lat, lon, *CLIMATE_PERIOD)
        soil = get_soil_properties(lat, lon)
        out["sites"][name] = {"lat": lat, "lon": lon, "climate": c, "soilgrids": soil}
    SITE_DATA.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    return out


def site_climate():
    """Média dos dois locais (TerraClimate) ou, sem cache, o clima reconstruído."""
    if SITE_DATA.exists():
        d = json.loads(SITE_DATA.read_text())["sites"].values()
        temp = np.mean([s["climate"]["temp"] for s in d], axis=0)
        precip = np.mean([s["climate"]["precip"] for s in d], axis=0)
        pet = np.mean([s["climate"]["pet"] for s in d], axis=0)
        clay = float(np.mean([s["soilgrids"]["clay_fraction"] for s in d]) * 100)
        return temp, precip, pet, clay, "TerraClimate 1991-2011 (média Rio Verde + Montividiu)"
    precip = _P * 1600.0 / _P.sum()
    return _TEMP_DESC, precip, thornthwaite_pet(_TEMP_DESC, LATITUDE), 55.0, "reconstruído da descrição do artigo"


TEMP, PRECIP, PET, SOILGRIDS_CLAY_PCT, CLIMATE_SOURCE = site_climate()
# Argila: a mesma fonte que o app usa por padrão (SoilGrids), para consistência.
# (O artigo informa argila+silte de 55-73%; SoilGrids dá argila de ~32-44% nos locais.)
CLAY_PCT = SOILGRIDS_CLAY_PCT

# Sistemas (entradas de C do artigo; cobertura e qualidade do resíduo do RothC)
SYSTEMS = {
    #       entrada tC/ha/ano, DPM/RPM, meses com cobertura, fator de preparo (F_MG)
    "CE": dict(input=4.3, dpm_rpm=0.25, months=12, f_mg=1.0),     # vegetação nativa (floresta/savana tropical)
    "CT": dict(input=1.5, dpm_rpm=1.44, months=5, f_mg=F_TILLAGE["moist"]["conventional"]),
    "NT": dict(input=5.3, dpm_rpm=1.44, months=11, f_mg=F_TILLAGE["moist"]["no_till"]),
}

CT_YEARS_BEFORE_NT = 10
CT_YEARS_REFERENCE = 25


def load_observations(fraction_0_30: float = None):
    frac = FRACTION_0_30_OF_0_40 if fraction_0_30 is None else fraction_0_30
    rows = []
    with open(DATA) as f:
        lines = [l for l in f if not l.startswith("#")]
    for r in csv.DictReader(lines):
        r["soc_0_40_tC_ha"] = float(r["soc_tC_ha"])
        r["soc_tC_ha"] = float(r["soc_tC_ha"]) * frac        # convertido para 0-30 cm
        r["sd"] = float(r["sd"]) * frac
        r["nt_age"] = int(r["nt_age"]) if r["nt_age"] else None
        rows.append(r)
    return rows


def _annual_map(system: str, k_scale: float, ct_rate: float = None):
    s = dict(SYSTEMS[system])
    if system == "CT" and ct_rate is not None:
        s["f_mg"] = 1.0 / ct_rate
    a = rothc.temperature_modifier(TEMP)
    b = rothc.moisture_modifier(PRECIP, PET, CLAY_PCT, DEPTH_CM)
    c = rothc.soil_cover_vector(s["months"])
    fb, fh = rothc.clay_partition(CLAY_PCT)
    rate = a * b * c * k_scale / s["f_mg"]
    M = rothc._monthly_matrices(rate, fb, fh)
    u = rothc._input_vector(np.full(12, s["input"] / 12.0), s["dpm_rpm"])
    return rothc.annual_map(M, u)


def native_equilibrium(k_scale: float):
    """Compartimentos ativos de equilíbrio sob Cerrado e IOM autoconsistente."""
    A, b = _annual_map("CE", k_scale)
    active = rothc.equilibrium_pools(A, b)
    total = float(active.sum())
    for _ in range(200):                       # S = ativo + IOM(S)
        total = float(active.sum()) + float(rothc.inert_organic_matter(total))
    iom = total - float(active.sum())
    return active, iom


def history(k_scale: float, ct_years: int, nt_years: int = 0, ct_rate: float = None):
    """Estoque total (tC/ha) após Cerrado -> CT (ct_years) -> NT (nt_years)."""
    pools, iom = native_equilibrium(k_scale)
    A_ct, b_ct = _annual_map("CT", k_scale, ct_rate)
    A_nt, b_nt = _annual_map("NT", k_scale)
    for _ in range(ct_years):
        pools = A_ct @ pools + b_ct
    traj = [float(pools.sum()) + iom]
    for _ in range(nt_years):
        pools = A_nt @ pools + b_nt
        traj.append(float(pools.sum()) + iom)
    return traj


def fit_targets(obs):
    ce = np.mean([o["soc_tC_ha"] for o in obs if o["system"] == "CE"])
    ct = next(o["soc_tC_ha"] for o in obs if o["system"] == "CT")
    return ce, ct


def native_stock(k_scale):
    pools, iom = native_equilibrium(k_scale)
    return float(pools.sum()) + iom


def _bisect(f, lo, hi, n=80):
    """Raiz de f crescente/decrescente monotônica em [lo, hi] (escala log)."""
    flo = f(lo)
    for _ in range(n):
        mid = np.sqrt(lo * hi)
        fm = f(mid)
        if np.sign(fm) == np.sign(flo):
            lo, flo = mid, fm
        else:
            hi = mid
    return float(np.sqrt(lo * hi))


def fit(obs):
    """K_SCALE pelo equilíbrio do Cerrado; CT_RATE só como diagnóstico (não usado)."""
    ce_obs, ct_obs = fit_targets(obs)
    k = _bisect(lambda x: native_stock(x) - ce_obs, 0.02, 3.0)
    ct_rate_diag = _bisect(lambda r: history(k, CT_YEARS_REFERENCE, ct_rate=r)[0] - ct_obs, 0.3, 5.0)
    return k, ct_rate_diag


def validate(obs, k_scale, ct_years=CT_YEARS_BEFORE_NT, ct_rate=None):
    nt = [o for o in obs if o["system"] == "NT"]
    max_age = max(o["nt_age"] for o in nt)
    traj = history(k_scale, ct_years, max_age, ct_rate)
    pred = np.array([traj[o["nt_age"]] for o in nt])
    meas = np.array([o["soc_tC_ha"] for o in nt])
    err = pred - meas
    return {
        "n": len(nt),
        "rmse_tC_ha": round(float(np.sqrt(np.mean(err ** 2))), 2),
        "bias_tC_ha": round(float(np.mean(err)), 2),
        "rrmse_pct": round(float(np.sqrt(np.mean(err ** 2)) / meas.mean() * 100), 1),
        "pred_vs_obs": [(o["field"], o["sampling_year"], round(p, 1), o["soc_tC_ha"]) for o, p in zip(nt, pred)],
        "trajectory": [round(v, 1) for v in traj],
    }


def run(write=True, verbose=True):
    obs = load_observations()
    ce_obs, ct_obs = fit_targets(obs)
    k, ct_rate = fit(obs)
    ce_mod = native_stock(k)
    ct_mod = history(k, CT_YEARS_REFERENCE)[0]
    ce_raw = native_stock(1.0)
    ct_raw = history(1.0, CT_YEARS_REFERENCE)[0]
    val = validate(obs, k)
    val_raw = validate(obs, 1.0)
    sens = {y: validate(obs, k, y)["rmse_tC_ha"] for y in (7, 10, 15)}
    sens_depth = {}
    for frac in (0.75, 0.79, 0.83):
        o2 = load_observations(frac)
        k2, _ = fit(o2)
        sens_depth[frac] = {"k_scale": round(k2, 3), "rmse": validate(o2, k2)["rmse_tC_ha"]}
    traj = val["trajectory"]
    rate_first10 = (traj[10] - traj[0]) / 10
    ipcc_ct_rate = SYSTEMS["NT"]["f_mg"] / SYSTEMS["CT"]["f_mg"]

    report = {
        "k_scale": round(k, 4),
        "diagnostic_ct_rate_rejected": round(ct_rate, 3),
        "ipcc_ct_rate_equivalent": round(ipcc_ct_rate, 3),
        "source": "Corbeels et al. (2016) Sci. Rep. 6:21450, doi:10.1038/srep21450 — Rio Verde/Montividiu (GO)",
        "calibrated_on": date.today().isoformat(),
        "fit": {"cerrado_obs": round(ce_obs, 1), "cerrado_model": round(ce_mod, 1),
                "ct25_obs": ct_obs, "ct25_model": round(ct_mod, 1)},
        "fit_uncalibrated": {"cerrado_model": round(ce_raw, 1), "ct25_model": round(ct_raw, 1)},
        "validation_nt": {k_: v for k_, v in val.items() if k_ != "pred_vs_obs"},
        "validation_nt_uncalibrated": {k_: v for k_, v in val_raw.items() if k_ in ("rmse_tC_ha", "bias_tC_ha", "rrmse_pct")},
        "sensitivity_ct_years_rmse": sens,
        "sensitivity_depth_fraction": sens_depth,
        "nt_rate_first_10y_tC_ha_yr": round(rate_first10, 2),
        "assumptions": {"clay_pct": CLAY_PCT, "depth_cm": DEPTH_CM,
                        "fraction_0_30_of_0_40": FRACTION_0_30_OF_0_40, "ct_years_before_nt": CT_YEARS_BEFORE_NT,
                        "climate": CLIMATE_SOURCE, "soilgrids_clay_pct_sites": round(SOILGRIDS_CLAY_PCT, 1)},
    }
    if verbose:
        print(f"K_SCALE = {k:.3f} (RothC padrão = 1.0)")
        print(f"[diagnóstico] fator próprio p/ CT seria {ct_rate:.2f} (<1 = incoerente; IPCC usa {ipcc_ct_rate:.2f}) -> descartado")
        print("Estoques em 0-30 cm (convertidos de 0-40 cm):")
        print(f"Cerrado nativo   obs {ce_obs:.1f} | padrão {ce_raw:.1f} | calibrado {ce_mod:.1f} tC/ha")
        print(f"25 anos de CT    obs {ct_obs:.1f} | padrão {ct_raw:.1f} | calibrado {ct_mod:.1f} tC/ha  (verificação, não ajustado)")
        print(f"Validação plantio direto (n={val['n']}, não usados no ajuste):")
        print(f"   RMSE padrão {val_raw['rmse_tC_ha']} tC/ha (viés {val_raw['bias_tC_ha']:+}) | "
              f"calibrado {val['rmse_tC_ha']} tC/ha (viés {val['bias_tC_ha']:+}, {val['rrmse_pct']}%)")
        for f_, y, p, m in val["pred_vs_obs"]:
            print(f"   {y} {f_:6s} modelo {p:5.1f}  medido {m:5.1f}")
        print(f"Sensibilidade (anos de CT antes do PD -> RMSE): {sens}")
        print(f"Sensibilidade (fração 0-30/0-40 -> K_SCALE, RMSE): {sens_depth}")
        print(f"Taxa média nos 10 primeiros anos de PD: {rate_first10:+.2f} tC/ha/ano")
    if write:
        # preserva as calibrações dos outros biomas (calibration/biomes.py)
        biomes = {}
        if PARAMS.exists():
            biomes = json.loads(PARAMS.read_text()).get("biomes", {})
        biomes["cerrado"] = {"k_scale": report["k_scale"], "source": report["source"],
                             "validation_rmse_tC_ha": report["validation_nt"]["rmse_tC_ha"],
                             "method": "equilíbrio do Cerrado nativo + validação em 14 talhões de plantio direto"}
        report["biomes"] = biomes
        PARAMS.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    return report


if __name__ == "__main__":
    import sys
    if "--fetch" in sys.argv:
        d = fetch_site_data()
        for n, v in d["sites"].items():
            print(n, "chuva", round(sum(v["climate"]["precip"])), "mm | argila SoilGrids",
                  v["soilgrids"]["clay_fraction"], "| COS", v["soilgrids"]["soc_stock_tC_ha"], "tC/ha")
        print("Cache gravado. Rode de novo sem --fetch para calibrar.")
    else:
        run()
