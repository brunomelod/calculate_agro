"""
Perfil do local a partir do MapBiomas e de bases globais (Google Earth Engine),
em UMA chamada ao servidor:

  - uso e cobertura da terra ano a ano (MapBiomas Coleção 11, 1985-2025, 30 m)
  - vigor da pastagem (MapBiomas Coleção 11, 2000-2025)
  - estoque de carbono orgânico do solo 0-30 cm (MapBiomas Solo Coleção 3,
    1985-2024, t/ha, 30 m)
  - argila 0-30 cm (MapBiomas Solo Coleção 3, médias das camadas 0-10, 10-20, 20-30 cm)
  - altitude (SRTM 30 m) e ecorregião (RESOLVE Ecoregions 2017) -> bioma

Fora do Brasil o MapBiomas não tem dado; quem chama deve cair para o SoilGrids.
"""
import ee

from .soil_gee import _initialize_ee

MB = "projects/mapbiomas-public/assets/brazil/"
COVERAGE = MB + "lulc/collection11/mapbiomas_brazil_collection11_coverage_v3"
PASTURE_VIGOR = MB + "lulc/collection11/mapbiomas_brazil_collection11_pasture_vigor_v1"
SOIL_CARBON = MB + "soil/collection3/mapbiomas_brazil_collection3_soil_carbon_v1"
SOIL_CLAY = MB + "soil/collection3/mapbiomas_brazil_collection3_soil_clay_fraction_v1"
CLAY_DEPTHS_0_30 = ["000_010", "010_020", "020_030"]


def _series(values: dict, prefix: str):
    """{'carbon_1985': 40, ...} -> (anos, valores) ordenados, sem nulos."""
    out = []
    for k, v in (values or {}).items():
        if k.startswith(prefix) and v is not None:
            try:
                out.append((int(k[len(prefix):]), v))
            except ValueError:
                continue
    out.sort()
    return [y for y, _ in out], [v for _, v in out]


def get_site_profile(latitude: float, longitude: float, buffer_m: float = 60.0) -> dict:
    """
    Retorna:
      {
        "land_use": {"years": [...], "classes": [...]},          # classe MapBiomas (moda no entorno)
        "pasture_vigor": {"years": [...], "classes": [...]},     # 1 baixo, 2 médio, 3 alto
        "soc": {"years": [...], "values_tC_ha": [...]},          # MapBiomas Solo 0-30 cm
        "clay_fraction": float | None,                            # 0-1
        "elevation_m": float | None,
        "ecoregion": str | None,
      }
    """
    _initialize_ee()
    point = ee.Geometry.Point([longitude, latitude])
    region = point.buffer(buffer_m)

    coverage = ee.Image(COVERAGE)
    vigor = ee.Image(PASTURE_VIGOR)
    soc = ee.Image(SOIL_CARBON)
    clay = (ee.ImageCollection(SOIL_CLAY)
            .filter(ee.Filter.inList("depth", CLAY_DEPTHS_0_30))
            .select("clay_fraction").mean().rename("clay"))
    elev = ee.Image("USGS/SRTMGL1_003").select("elevation").rename("elev")
    eco = ee.FeatureCollection("RESOLVE/ECOREGIONS/2017").filterBounds(point).aggregate_array("ECO_NAME")

    mode = dict(reducer=ee.Reducer.mode(), geometry=region, scale=30, maxPixels=1e8)
    mean = dict(reducer=ee.Reducer.mean(), geometry=region, scale=30, maxPixels=1e8)
    data = ee.Dictionary({
        "coverage": coverage.reduceRegion(**mode),
        "vigor": vigor.reduceRegion(**mode),
        "numeric": soc.addBands(clay).addBands(elev).reduceRegion(**mean),
        "eco": eco,
    }).getInfo()

    lu_years, lu_classes = _series(data.get("coverage"), "classification_")
    vg_years, vg_classes = _series(data.get("vigor"), "classification_")
    num = data.get("numeric") or {}
    soc_years, soc_values = _series(num, "carbon_")

    clay_raw = num.get("clay")
    clay_fraction = None
    if clay_raw is not None:
        # MapBiomas Solo publica argila em % (0-100); aceita também g/kg ou fração
        clay_fraction = clay_raw / 1000.0 if clay_raw > 100 else clay_raw / 100.0 if clay_raw > 1 else clay_raw
        clay_fraction = round(max(0.01, min(0.95, float(clay_fraction))), 3)

    eco_names = data.get("eco") or []
    return {
        "land_use": {"years": lu_years, "classes": [int(c) for c in lu_classes]},
        "pasture_vigor": {"years": vg_years, "classes": [int(c) for c in vg_classes]},
        "soc": {"years": soc_years, "values_tC_ha": [round(float(v), 1) for v in soc_values]},
        "clay_fraction": clay_fraction,
        "elevation_m": round(float(num["elev"]), 0) if num.get("elev") is not None else None,
        "ecoregion": eco_names[0] if eco_names else None,
        "source": "mapbiomas_c11_solo_c3",
    }
