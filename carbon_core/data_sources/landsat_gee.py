"""
NDVI mensal do Landsat 8 e 9 (Coleção 2, nível 2, Google Earth Engine) para
preencher meses sem imagem limpa do Sentinel-2 — comum na Amazônia e no litoral,
onde a nebulosidade é alta boa parte do ano.

Por que não radar (Sentinel-1)? O radar enxerga através das nuvens, mas não mede
NDVI; convertê-lo em biomassa exige um modelo calibrado por cultura. O Landsat
é óptico como o Sentinel-2 (NDVI comparável), com passagens em outros dias, o
que aumenta a chance de pegar uma janela sem nuvem.
"""
import ee

from .soil_gee import _initialize_ee


def _mask_and_ndvi(img):
    qa = img.select("QA_PIXEL")
    # bits: 1 nuvem dilatada, 2 cirrus, 3 nuvem, 4 sombra de nuvem
    clear = (qa.bitwiseAnd(1 << 1).eq(0)
             .And(qa.bitwiseAnd(1 << 2).eq(0))
             .And(qa.bitwiseAnd(1 << 3).eq(0))
             .And(qa.bitwiseAnd(1 << 4).eq(0)))
    red = img.select("SR_B4").multiply(0.0000275).add(-0.2)
    nir = img.select("SR_B5").multiply(0.0000275).add(-0.2)
    ndvi = nir.subtract(red).divide(nir.add(red)).rename("ndvi")
    return ndvi.updateMask(clear).copyProperties(img, ["system:time_start"])


def get_monthly_ndvi(latitude: float, longitude: float, start_date: str, end_date: str,
                     buffer_size: float = 0.01, min_valid_fraction: float = 0.3) -> dict:
    """
    Retorna {"YYYY-MM": ndvi_médio} para os meses do período com cena Landsat
    sem nuvem cobrindo ao menos `min_valid_fraction` da área.
    """
    _initialize_ee()
    h = buffer_size / 2.0
    region = ee.Geometry.Rectangle([longitude - h, latitude - h, longitude + h, latitude + h])
    col = (ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
           .merge(ee.ImageCollection("LANDSAT/LC09/C02/T1_L2"))
           .filterBounds(region).filterDate(start_date, end_date)
           .map(_mask_and_ndvi))

    def per_image(img):
        stats = img.reduceRegion(ee.Reducer.mean().combine(ee.Reducer.count(), sharedInputs=True),
                                 region, 30, maxPixels=1e8)
        total = ee.Image.constant(1).reduceRegion(ee.Reducer.count(), region, 30, maxPixels=1e8).get("constant")
        return ee.Feature(None, {
            "month": ee.Date(img.get("system:time_start")).format("YYYY-MM"),
            "ndvi": stats.get("ndvi_mean"),
            "frac": ee.Number(stats.get("ndvi_count")).divide(ee.Number(total)),
        })

    feats = ee.FeatureCollection(col.map(per_image)).filter(ee.Filter.notNull(["ndvi"])).getInfo()
    by_month = {}
    for f in feats.get("features", []):
        p = f.get("properties", {})
        if p.get("ndvi") is None or (p.get("frac") or 0) < min_valid_fraction:
            continue
        by_month.setdefault(p["month"], []).append(float(p["ndvi"]))
    return {m: round(sum(v) / len(v), 3) for m, v in sorted(by_month.items())}
