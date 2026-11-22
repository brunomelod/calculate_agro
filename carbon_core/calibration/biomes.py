"""
Calibração do RothC por bioma a partir de uma planilha de áreas de referência.

Mesmo método usado no Cerrado (calibration/cerrado.py): ajusta K_SCALE, o
multiplicador das taxas de decomposição, para que a vegetação nativa fique em
equilíbrio com o estoque de carbono medido. Os efeitos de manejo continuam os
do IPCC 2019.

Planilha: data/biomes_reference_sites.csv (uma linha por área nativa medida)
  biome               cerrado | amazonia | mata_atlantica | caatinga | pampa | pantanal
  site                nome do local
  lat, lon            coordenadas (graus decimais)
  clay_pct            argila 0-30 cm (%)
  soc_0_30_tC_ha      estoque de C orgânico medido em 0-30 cm (tC/ha)
  native_input_tC_ha  entrada anual de C da vegetação (serrapilheira + raízes), tC/ha/ano
  dpm_rpm             qualidade do resíduo (0.25 floresta/savana arbórea; 0.67 campo)
  reference           artigo / relatório de onde vieram os dados

Clima de cada local: TerraClimate (Earth Engine), gravado em cache
data/biomes_reference_climate.json na primeira execução (--fetch).

Um bioma só passa a "calibrado" com pelo menos MIN_SITES áreas. K_SCALE do
bioma = mediana dos K_SCALE por local (robusto a um local atípico).

Uso:
  python -m carbon_core.calibration.biomes --fetch   # baixa o clima dos locais novos
  python -m carbon_core.calibration.biomes           # calibra e grava em params.json
"""
import csv
import json
from pathlib import Path

import numpy as np

from .. import rothc

HERE = Path(__file__).parent
SITES_CSV = HERE / "data" / "biomes_reference_sites.csv"
CLIMATE_CACHE = HERE / "data" / "biomes_reference_climate.json"
PARAMS = HERE / "params.json"
MIN_SITES = 3
CLIMATE_PERIOD = ("1995-01-01", "2024-12-31")


def load_sites(path: Path = SITES_CSV) -> list:
    if not path.exists():
        return []
    with open(path) as f:
        rows = [r for r in csv.DictReader(l for l in f if not l.startswith("#")) if r.get("biome")]
    for r in rows:
        for k in ("lat", "lon", "clay_pct", "soc_0_30_tC_ha", "native_input_tC_ha", "dpm_rpm"):
            r[k] = float(r[k])
    return rows


def _site_key(r) -> str:
    return f"{r['lat']:.4f},{r['lon']:.4f}"


def fetch_climate(rows: list) -> dict:
    from ..data_sources import get_monthly_climate
    cache = json.loads(CLIMATE_CACHE.read_text()) if CLIMATE_CACHE.exists() else {}
    for r in rows:
        key = _site_key(r)
        if key not in cache:
            c = get_monthly_climate(r["lat"], r["lon"], *CLIMATE_PERIOD)
            cache[key] = {"temp": c["temp"], "precip": c["precip"], "pet": c["pet"], "site": r["site"]}
    CLIMATE_CACHE.write_text(json.dumps(cache, indent=1, ensure_ascii=False))
    return cache


def equilibrium_total(k_scale: float, clay_pct: float, climate: dict, annual_input: float, dpm_rpm: float) -> float:
    """Estoque total de equilíbrio (ativo + IOM de Falloon, autoconsistente) sob vegetação nativa."""
    rate = rothc._rate_modifier(climate["temp"], climate["precip"], climate["pet"], clay_pct,
                                rothc.DEFAULT_DEPTH_CM, rothc.soil_cover_vector(12), k_scale)
    fb, fh = rothc.clay_partition(clay_pct)
    A, b = rothc.annual_map(rothc._monthly_matrices(rate, fb, fh),
                            rothc._input_vector(np.full(12, annual_input / 12.0), dpm_rpm))
    active = float(rothc.equilibrium_pools(A, b).sum())
    total = active
    for _ in range(50):          # T = ativo + 0.049 T^1.139
        total = active + float(rothc.inert_organic_matter(total))
    return total


def fit_site(row: dict, climate: dict) -> float:
    """K_SCALE que leva o equilíbrio nativo ao estoque medido (bisseção em escala log)."""
    lo, hi = 0.05, 5.0
    target = row["soc_0_30_tC_ha"]
    args = (row["clay_pct"], climate, row["native_input_tC_ha"], row["dpm_rpm"])
    if equilibrium_total(hi, *args) > target or equilibrium_total(lo, *args) < target:
        raise ValueError(f"{row['site']}: estoque medido fora do alcance do modelo (confira entrada/argila)")
    for _ in range(60):
        mid = float(np.sqrt(lo * hi))
        if equilibrium_total(mid, *args) > target:
            lo = mid
        else:
            hi = mid
    return float(np.sqrt(lo * hi))


def run(write: bool = True, verbose: bool = True) -> dict:
    rows = load_sites()
    if not rows:
        if verbose:
            print(f"Nenhuma área de referência em {SITES_CSV.name}. Preencha a planilha (veja o cabeçalho).")
        return {}
    cache = json.loads(CLIMATE_CACHE.read_text()) if CLIMATE_CACHE.exists() else {}
    missing = [r["site"] for r in rows if _site_key(r) not in cache]
    if missing:
        raise SystemExit(f"Sem clima em cache para: {', '.join(missing)}. Rode com --fetch.")

    by_biome = {}
    for r in rows:
        k = fit_site(r, cache[_site_key(r)])
        by_biome.setdefault(r["biome"], []).append((r, k))
        if verbose:
            print(f"{r['biome']:15s} {r['site']:30s} K_SCALE {k:.3f}")

    params = json.loads(PARAMS.read_text()) if PARAMS.exists() else {}
    biomes = params.get("biomes", {})
    report = {}
    for biome, items in by_biome.items():
        ks = np.array([k for _, k in items])
        entry = {
            "n_sites": len(items),
            "k_scale_sites": [round(float(k), 3) for k in ks],
            "k_scale": round(float(np.median(ks)), 4) if len(items) >= MIN_SITES else None,
            "source": "; ".join(sorted({r["reference"] for r, _ in items})),
            "method": "equilíbrio da vegetação nativa (mediana por local)",
        }
        report[biome] = entry
        if biome == "cerrado":
            continue        # o Cerrado tem calibração própria (cerrado.py), com validação
        if entry["k_scale"] is not None:
            biomes[biome] = entry
        if verbose:
            status = "CALIBRADO" if entry["k_scale"] else f"insuficiente (mínimo {MIN_SITES} áreas)"
            print(f"-> {biome}: {status} (n={len(items)}, mediana {np.median(ks):.3f})")
    if write and params:
        params["biomes"] = biomes
        PARAMS.write_text(json.dumps(params, indent=2, ensure_ascii=False))
    return report


if __name__ == "__main__":
    import sys
    if "--fetch" in sys.argv:
        fetch_climate(load_sites())
        print("Clima gravado em cache. Rode de novo sem --fetch para calibrar.")
    else:
        run()
