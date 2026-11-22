"""
Estoque de carbono a partir do laudo de análise de solo.

Laudos brasileiros costumam trazer matéria orgânica (MO) em % (dag/kg) ou
g/dm³, ou carbono orgânico em % ou g/kg, numa amostra de 0-20 cm. O modelo
trabalha com o estoque em tC/ha na camada 0-30 cm.

- MO -> C: fator de van Bemmelen (C = MO / 1,724), o usado pelos laboratórios.
- Valores em massa (%, g/kg) precisam de densidade do solo. Se ela não for
  informada, é estimada pela argila (aproximação simples para solos
  tropicais; medir a densidade melhora bastante o resultado).
- Valores em volume (g/dm³) já embutem a densidade.
- Amostras mais rasas que 30 cm são extrapoladas assumindo que a camada
  abaixo da amostra tem 80% da concentração da camada amostrada.
"""
from typing import Optional

VAN_BEMMELEN = 1.724
DEEPER_LAYER_RATIO = 0.80
TARGET_DEPTH_CM = 30.0

UNITS = ("mo_pct", "mo_g_dm3", "c_pct", "c_g_kg")


def estimate_bulk_density(clay_fraction: Optional[float]) -> float:
    """Densidade (g/cm³) estimada pela argila: arenosos ~1,5; muito argilosos ~1,1."""
    clay_pct = 35.0 if clay_fraction is None else clay_fraction * 100.0
    return round(min(1.60, max(0.90, 1.60 - 0.0075 * clay_pct)), 2)


def soc_stock_from_lab(
    value: float,
    unit: str,
    depth_cm: float = 20.0,
    bulk_density: Optional[float] = None,
    clay_fraction: Optional[float] = None,
) -> dict:
    """
    Retorna {"soc_stock_tC_ha", "bulk_density", "bulk_density_estimated",
             "carbon_g_kg" (ou None), "depth_cm", "extrapolated"}.
    """
    if unit not in UNITS:
        raise ValueError(f"Unidade inválida: {unit}")
    if value is None or value <= 0:
        raise ValueError("Valor de MO/C deve ser positivo")
    depth_cm = float(depth_cm or 20.0)
    if not 5.0 <= depth_cm <= 100.0:
        raise ValueError("Profundidade da amostra deve estar entre 5 e 100 cm")

    bd_estimated = bulk_density is None
    bd = estimate_bulk_density(clay_fraction) if bd_estimated else float(bulk_density)

    carbon_g_kg = None
    if unit == "mo_g_dm3":
        # g/dm³ = kg/m³ -> tC/ha = Cvol * profundidade(cm) * 0,1
        c_vol = value / VAN_BEMMELEN
        stock_sample = c_vol * depth_cm * 0.1
        bd_estimated = False   # densidade já embutida
        bd = None
    else:
        if unit == "mo_pct":
            carbon_g_kg = value * 10.0 / VAN_BEMMELEN
        elif unit == "c_pct":
            carbon_g_kg = value * 10.0
        else:
            carbon_g_kg = value
        stock_sample = carbon_g_kg * bd * depth_cm * 0.1

    if depth_cm < TARGET_DEPTH_CM:
        per_cm = stock_sample / depth_cm
        stock = stock_sample + per_cm * DEEPER_LAYER_RATIO * (TARGET_DEPTH_CM - depth_cm)
    else:
        stock = stock_sample * TARGET_DEPTH_CM / depth_cm

    return {
        "soc_stock_tC_ha": round(stock, 1),
        "bulk_density": bd,
        "bulk_density_estimated": bd_estimated,
        "carbon_g_kg": round(carbon_g_kg, 2) if carbon_g_kg is not None else None,
        "depth_cm": depth_cm,
        "extrapolated": depth_cm != TARGET_DEPTH_CM,
    }
