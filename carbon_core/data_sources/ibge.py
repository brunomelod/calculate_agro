"""
Bioma oficial (IBGE, Biomas do Brasil 1:250.000) para um ponto, pelo serviço
WFS público do IBGE. Uma consulta por ponto, sem baixar o mapa.
"""
from functools import lru_cache

import requests

WFS_URL = "https://geoservicos.ibge.gov.br/geoserver/ows"
LAYER = "CREN:lm_bioma_250"

_BIOME_KEYS = {
    "cerrado": "cerrado", "amazônia": "amazonia", "amazonia": "amazonia",
    "mata atlântica": "mata_atlantica", "mata atlantica": "mata_atlantica",
    "caatinga": "caatinga", "pampa": "pampa", "pantanal": "pantanal",
}


def biome_key(name: str):
    return _BIOME_KEYS.get((name or "").strip().lower())


def get_biome(latitude: float, longitude: float, timeout: float = 20.0):
    """Retorna a chave do bioma ('cerrado', 'amazonia', ...) ou None (fora do Brasil)."""
    return _get_biome(round(latitude, 3), round(longitude, 3), timeout)


@lru_cache(maxsize=2048)
def _get_biome(latitude: float, longitude: float, timeout: float):
    params = {
        "service": "WFS", "version": "1.0.0", "request": "GetFeature", "typeName": LAYER,
        "outputFormat": "application/json", "propertyName": "bioma",
        "CQL_FILTER": f"INTERSECTS(geom,POINT({longitude:.6f} {latitude:.6f}))",
    }
    r = requests.get(WFS_URL, params=params, timeout=timeout)
    r.raise_for_status()
    feats = r.json().get("features") or []
    if not feats:
        return None
    return biome_key(feats[0].get("properties", {}).get("bioma"))
