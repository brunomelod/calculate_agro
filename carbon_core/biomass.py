def ndvi_to_biomass(ndvi_mean: float) -> float:
    """
    Converte NDVI médio anual em biomassa aérea estimada (t/ha).

    Modelo simplificado e conservador.
    Valores típicos agrícolas ficam entre 3 e 12 t/ha.
    """
    if ndvi_mean < 0:
        return 0.0

    biomass = ndvi_mean * 10.0
    return round(biomass, 3)
