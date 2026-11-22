def ndvi_to_biomass(ndvi_mean: float, crop_type: str = "generic") -> float:
    """
    Converte NDVI médio anual em biomassa aérea estimada (t/ha).

    Modelo simplificado e conservador, com parametrização por cultura.
    Observação: estes parâmetros são heurísticos iniciais; ideal é calibrar por região/cultura.
    """
    if ndvi_mean is None or ndvi_mean < 0:
        return 0.0

    crop = (crop_type or "generic").strip().lower()

    # a, b, min, max (t/ha) — valores conservadores para “indicador”
    params = {
        "generic": (10.0, 0.0, 0.0, 20.0),
        "soybean": (12.0, 0.0, 0.0, 18.0),
        "corn": (15.0, 0.0, 0.0, 30.0),
        "soy_corn": (24.0, 0.0, 0.0, 40.0),   # duas safras no ano (heurístico)
        "soy_wheat": (22.0, 0.0, 0.0, 36.0),  # soja (verão) + trigo (inverno)
        "sugarcane": (25.0, 0.0, 0.0, 60.0),
        "coffee": (10.0, 1.0, 0.0, 25.0),
        "cotton": (12.0, 0.0, 0.0, 20.0),
        "rice": (12.0, 0.0, 0.0, 22.0),
        "rice_irrigated": (14.0, 0.0, 0.0, 24.0),
        "beans": (10.0, 0.0, 0.0, 16.0),
        "wheat": (11.0, 0.0, 0.0, 18.0),
        "sorghum": (12.0, 0.0, 0.0, 22.0),
        "cassava": (14.0, 0.0, 0.0, 35.0),
        "pasture": (8.0, 0.0, 0.0, 20.0),
        "ilpf": (20.0, 0.0, 0.0, 35.0),       # soja + braquiária no mesmo ano
        "eucalyptus": (22.0, 0.0, 0.0, 35.0), # produção aérea anual (madeira + folhas + galhos)
    }

    a, b, mn, mx = params.get(crop, params["generic"])
    biomass = a * float(ndvi_mean) + b
    biomass = max(mn, min(mx, biomass))
    return round(biomass, 3)
