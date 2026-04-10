from typing import Optional
from .constants import FC, CO2_EQ
from .biomass import ndvi_to_biomass
from .soil import stabilization_factor
from .climate import decomposition_loss
from .data_sources import fetch_ndvi_from_sentinel2, get_clay_fraction, get_climate_data
from .uncertainty import monte_carlo_carbon_balance


def calculate_annual_carbon_balance(
    ndvi_mean: float,
    clay_fraction: float,
    temperature: float,
    precipitation: float,
    crop_type: str = "generic"
) -> dict:
    """
    Calcula o balanço anual de carbono no solo (ΔSOC).

    Retorna:
    - ΔSOC (tC/ha/ano)
    - CO2 equivalente (tCO2e/ha/ano)
    """

    # 1. Biomassa aérea
    biomass = ndvi_to_biomass(ndvi_mean, crop_type=crop_type)

    # 2. Entrada de carbono
    carbon_input = biomass * FC

    # 3. Estabilização no solo
    f_stab = stabilization_factor(clay_fraction)
    stabilized_c = carbon_input * f_stab

    # 4. Perdas por decomposição
    losses = decomposition_loss(
        stabilized_c,
        temperature,
        precipitation
    )

    # 5. Balanço líquido
    delta_soc = stabilized_c - losses
    co2e = delta_soc * CO2_EQ

    return {
        "biomass_t_ha": round(biomass, 3),
        "carbon_input_tC_ha": round(carbon_input, 3),
        "stabilized_carbon_tC_ha": round(stabilized_c, 3),
        "carbon_loss_tC_ha": round(losses, 3),
        "delta_soc_tC_ha": round(delta_soc, 3),
        "co2e_t_ha": round(co2e, 3)
    }


def calculate_annual_carbon_balance_from_location(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    client_id: str,
    client_secret: str,
    crop_type: str = "generic",
    clay_fraction: Optional[float] = None,
    temperature: Optional[float] = None,
    precipitation: Optional[float] = None,
    buffer_size: float = 0.01,
    max_cloud_coverage: int = 20
) -> dict:
    """
    Calcula o balanço de carbono usando dados reais.
    Se parâmetros não forem fornecidos, busca automaticamente:
    - clay_fraction: do SoilGrids via GEE
    - temperature: do TerraClimate via GEE
    - precipitation: do TerraClimate via GEE
    
    Args:
        latitude: Latitude da área (graus decimais)
        longitude: Longitude da área (graus decimais)
        start_date: Data inicial (formato: 'YYYY-MM-DD')
        end_date: Data final (formato: 'YYYY-MM-DD')
        client_id: Client ID do Sentinel Hub
        client_secret: Client Secret do Sentinel Hub
        clay_fraction: Fração de argila no solo (0-1). Se None, busca automaticamente.
        temperature: Temperatura média anual (°C). Se None, busca automaticamente.
        precipitation: Precipitação anual (mm). Se None, busca automaticamente.
        buffer_size: Tamanho do buffer em graus (padrão ~1km)
        max_cloud_coverage: Cobertura de nuvens máxima (%)
    
    Returns:
        dict com resultados do balanço de carbono + metadados
    """
    ndvi_data = fetch_ndvi_from_sentinel2(
        latitude=latitude,
        longitude=longitude,
        start_date=start_date,
        end_date=end_date,
        client_id=client_id,
        client_secret=client_secret,
        buffer_size=buffer_size,
        max_cloud_coverage=max_cloud_coverage
    )
    
    if clay_fraction is None:
        clay_fraction = get_clay_fraction(latitude, longitude)
        print(f"📊 Fração de argila obtida automaticamente: {clay_fraction:.3f}")
    
    if temperature is None or precipitation is None:
        temp, precip = get_climate_data(latitude, longitude, start_date, end_date)
        if temperature is None:
            temperature = temp
            print(f"🌡️  Temperatura obtida automaticamente: {temperature:.1f}°C")
        if precipitation is None:
            precipitation = precip
            print(f"🌧️  Precipitação obtida automaticamente: {precipitation:.0f} mm")
    
    result = calculate_annual_carbon_balance(
        ndvi_mean=ndvi_data["ndvi_mean"],
        clay_fraction=clay_fraction,
        temperature=temperature,
        precipitation=precipitation,
        crop_type=crop_type
    )
    
    uncertainty_result = monte_carlo_carbon_balance(
        ndvi_mean=ndvi_data["ndvi_mean"],
        clay_fraction=clay_fraction,
        temperature=temperature,
        precipitation=precipitation,
        crop_type=crop_type,
        n_simulations=10000
    )
    
    result["uncertainty"] = uncertainty_result
    result["ndvi_metadata"] = ndvi_data["metadata"]
    result["ndvi_timeseries"] = {
        "dates": ndvi_data["dates"],
        "values": ndvi_data["ndvi_values"]
    }
    result["clay_fraction_used"] = clay_fraction
    result["temperature_used"] = temperature
    result["precipitation_used"] = precipitation
    result["crop_type_used"] = crop_type
    
    return result
