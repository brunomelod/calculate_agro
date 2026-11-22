"""
Histórico de uso da terra (MapBiomas) -> estado inicial do solo no RothC.

O modelo parte do estoque de carbono medido (MapBiomas Solo, SoilGrids ou
laudo). O que o histórico muda é a DISTRIBUIÇÃO desse carbono entre os
compartimentos: uma área desmatada há 8 anos ainda tem muito carbono "herdado"
da vegetação nativa em compartimentos que se decompõem nos anos seguintes; uma
lavoura de 40 anos já está perto do equilíbrio. Sem isso, o modelo subestima
a perda em áreas recém-abertas (Matopiba, arco do desmatamento).

Como: simulamos o histórico ano a ano (equilíbrio da 1ª fase -> fases
seguintes) e usamos a forma resultante, reescalada para o estoque medido.
As entradas de C das fases passadas são valores típicos (só a forma importa,
não o nível absoluto).
"""
from typing import List, Optional

import numpy as np

from . import rothc

# Classes do MapBiomas (legenda Coleção 9-11) -> grupos usados pelo modelo
_GROUPS = {
    "native_forest": {1, 3, 5, 6, 49},
    "native_open": {4, 10, 11, 12, 13, 29, 32, 50, 77},
    "pasture": {15},
    "annual": {14, 18, 19, 20, 21, 39, 40, 41, 62},
    "perennial": {36, 46, 47, 35, 48},
    "plantation": {9},
}
CLASS_TO_GROUP = {c: g for g, cs in _GROUPS.items() for c in cs}

GROUP_LABELS = {
    "native_forest": "Vegetação nativa (floresta)",
    "native_open": "Vegetação nativa (savana/campo)",
    "pasture": "Pastagem",
    "annual": "Agricultura (lavoura temporária)",
    "perennial": "Cultura perene",
    "plantation": "Silvicultura",
    "other": "Outros (água, área urbana, sem vegetação)",
}
NATIVE = {"native_forest", "native_open"}

CLASS_LABELS = {
    3: "Formação florestal", 4: "Formação savânica", 5: "Mangue", 6: "Floresta alagável", 9: "Silvicultura",
    11: "Campo alagado", 12: "Formação campestre", 15: "Pastagem", 20: "Cana", 21: "Mosaico de usos",
    24: "Área urbana", 33: "Rio/lago", 35: "Dendê", 39: "Soja", 40: "Arroz", 41: "Outras lavouras temporárias",
    46: "Café", 47: "Citrus", 48: "Outras perenes", 49: "Restinga arborizada", 62: "Algodão",
}

# Entrada típica de C da vegetação nativa por bioma (tC/ha/ano) — define a forma do equilíbrio inicial.
# Cerrado: Corbeels et al. (2016); demais: ordem de grandeza da produtividade primária do bioma.
NATIVE_INPUT = {"cerrado": 4.3, "amazonia": 6.0, "mata_atlantica": 5.0, "caatinga": 2.5,
                "pampa": 3.5, "pantanal": 4.0}
PHASE_DEFAULTS = {
    #               entrada, DPM/RPM, meses com cobertura
    "native_forest": (None, 0.25, 12),
    "native_open":   (None, 0.67, 12),
    "pasture":       (3.0, 0.67, 12),
    "annual":        (2.5, 1.44, 7),
    "perennial":     (3.5, 0.67, 12),
    "plantation":    (4.0, 0.25, 12),
}

RECENT_CONVERSION_YEARS = 20   # IPCC: mudança de estoque considerada em 20 anos
PRE_SERIES_YEARS = 15          # uso já presente em 1985: abertura assumida ~15 anos antes (anos 1970)

# Ecorregiões (RESOLVE 2017) -> bioma; usado só se o serviço do IBGE falhar.
# Aproximado: as fronteiras das ecorregiões não coincidem com as dos biomas do IBGE.
_ECO_RULES = (
    ("cerrado", "cerrado"), ("campos rupestres", "cerrado"), ("chiquitano", "cerrado"),
    ("caatinga", "caatinga"), ("pantanal", "pantanal"), ("uruguayan savanna", "pampa"),
    ("atlantic", "mata_atlantica"), ("araucaria", "mata_atlantica"), ("serra do mar", "mata_atlantica"),
    ("bahia", "mata_atlantica"), ("pernambuco", "mata_atlantica"), ("alto paran", "mata_atlantica"),
    ("restinga", "mata_atlantica"),
)


def biome_from_ecoregion(eco_name: Optional[str]) -> Optional[str]:
    if not eco_name:
        return None
    n = eco_name.lower()
    for key, biome in _ECO_RULES:
        if key in n:
            return biome
    if any(k in n for k in ("moist forest", "várzea", "varzea", "igapó", "igapo", "amazon", "guianan", "savanna")):
        return "amazonia"
    return None   # IPCC: mudança de estoque considerada em 20 anos


def crop_group(crop_type: str) -> str:
    key = (crop_type or "").lower()
    if key == "pasture":
        return "pasture"
    if key == "coffee":
        return "perennial"
    if key == "eucalyptus":
        return "plantation"
    return "annual"


def _groups(classes: List[int]) -> List[str]:
    """Classe por ano -> grupo; anos 'outros' (água/nuvem/urbano) herdam o grupo anterior."""
    out, last = [], None
    for c in classes:
        g = CLASS_TO_GROUP.get(int(c), "other")
        if g == "other" and last is not None:
            g = last
        out.append(g)
        last = g
    # se começou com 'outros', herda o primeiro grupo válido
    first_valid = next((g for g in out if g != "other"), "other")
    return [first_valid if g == "other" else g for g in out]


def summarize(profile: dict, crop_type: str, biome: Optional[str]) -> Optional[dict]:
    """Resumo do histórico para o resultado e para montar as fases. None se não houver série."""
    lu = (profile or {}).get("land_use") or {}
    years, classes = lu.get("years") or [], lu.get("classes") or []
    if not years:
        return None
    groups = _groups(classes)
    segments = []
    for y, g in zip(years, groups):
        if segments and segments[-1]["group"] == g:
            segments[-1]["end"] = y
        else:
            segments.append({"group": g, "label": GROUP_LABELS[g], "start": y, "end": y})

    conversion_year = None
    for i in range(1, len(groups)):
        if groups[i - 1] in NATIVE and groups[i] not in NATIVE:
            conversion_year = years[i]          # última conversão de nativa para uso
    current_group = groups[-1]
    since_conv = (years[-1] - conversion_year + 1) if conversion_year else None

    vigor = (profile.get("pasture_vigor") or {})
    vigor_last = vigor.get("classes", [None])[-1] if vigor.get("classes") else None

    return {
        "source": "MapBiomas Coleção 11",
        "years": years,
        "classes": classes,
        "groups": groups,
        "segments": segments,
        "current_class": classes[-1],
        "current_class_label": CLASS_LABELS.get(classes[-1], GROUP_LABELS[current_group]),
        "current_group": current_group,
        "current_group_label": GROUP_LABELS[current_group],
        "conversion_year": conversion_year,
        "years_since_conversion": since_conv,
        "recent_conversion": bool(since_conv is not None and since_conv <= RECENT_CONVERSION_YEARS),
        "crop_group": crop_group(crop_type),
        "matches_crop": crop_group(crop_type) == current_group or (crop_type or "generic") == "generic"
                        or (crop_type == "ilpf" and current_group in ("annual", "pasture")),
        "pasture_vigor_last": vigor_last,
        "biome": biome,
    }


def build_phases(summary: Optional[dict], biome: Optional[str], current: dict, k_scale: float):
    """
    Fases para rothc.history_shape(). `current` = parâmetros do manejo atual
    {input, dpm_rpm, cover, rate_factor, flooded}. Retorna None quando o
    histórico não muda o estado inicial (uso único em toda a série).
    """
    if not summary:
        return None
    segs = list(summary["segments"])
    if len(segs) == 1 and segs[0]["group"] in NATIVE:
        return None                       # vegetação nativa contínua: equilíbrio
    if segs[0]["group"] not in NATIVE:
        # uso agropecuário já em 1985: abertura anterior à série, data desconhecida;
        # assume-se vegetação nativa até PRE_SERIES_YEARS antes do início do MapBiomas
        native = "native_open" if biome in ("cerrado", "caatinga", "pampa", "pantanal") else "native_forest"
        segs = [{"group": native, "start": None, "end": None}] + segs
        segs[1] = {**segs[1], "start": segs[1]["start"] - PRE_SERIES_YEARS}
    native_input = NATIVE_INPUT.get(biome or "", 4.3)
    phases = []
    for i, s in enumerate(segs):
        n_years = (s["end"] - s["start"] + 1) if s["start"] is not None else 0
        if i == len(segs) - 1:
            # fase atual: usa o manejo informado pelo usuário
            phases.append({**current, "years": n_years})
            continue
        inp, dpm, months = PHASE_DEFAULTS.get(s["group"], PHASE_DEFAULTS["annual"])
        phases.append({
            "years": n_years,
            "input": native_input if inp is None else inp,
            "dpm_rpm": dpm,
            "cover": rothc.soil_cover_vector(months),
            "rate_factor": k_scale,
        })
    return phases


def soc_trend(profile: dict, years: int = 10) -> Optional[dict]:
    """Tendência do estoque de C do MapBiomas Solo nos últimos `years` anos (tC/ha/ano)."""
    soc = (profile or {}).get("soc") or {}
    ys, vs = soc.get("years") or [], soc.get("values_tC_ha") or []
    if len(ys) < 5:
        return None
    ys, vs = np.array(ys[-years:], float), np.array(vs[-years:], float)
    slope = float(np.polyfit(ys, vs, 1)[0])
    return {"years": [int(y) for y in soc["years"]], "values_tC_ha": soc["values_tC_ha"],
            "slope_last_years_tC_ha_yr": round(slope, 3), "window_years": int(len(ys))}
