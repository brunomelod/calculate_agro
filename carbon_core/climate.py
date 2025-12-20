def decomposition_loss(
    stabilized_c: float,
    temperature: float,
    precipitation: float
) -> float:
    """
    Calcula perdas anuais de carbono por decomposição microbiana.

    temperature: °C (média anual)
    precipitation: mm/ano
    """

    # Taxa base anual de decomposição (conservadora)
    base_rate = 0.08

    # Ajuste por temperatura (Q10 simplificado)
    temp_factor = 1 + (temperature - 20) * 0.02
    temp_factor = max(temp_factor, 0.7)

    # Ajuste por umidade
    moisture_factor = 1 + (precipitation - 1000) * 0.0003
    moisture_factor = max(moisture_factor, 0.7)

    loss = stabilized_c * base_rate * temp_factor * moisture_factor
    return round(loss, 4)
