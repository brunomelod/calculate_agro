def stabilization_factor(clay_fraction: float) -> float:
    """
    Retorna a fração de carbono estabilizado no solo
    com base no teor de argila (% em fração).

    Referências: RothC / IPCC
    """
    if clay_fraction >= 0.40:
        return 0.30
    elif clay_fraction >= 0.20:
        return 0.25
    else:
        return 0.15
