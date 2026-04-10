import numpy as np
from typing import Dict, Tuple
from .constants import FC, CO2_EQ
from .biomass import ndvi_to_biomass
from .soil import stabilization_factor


UNCERTAINTIES = {
    "ndvi": 0.10,
    "clay_fraction": 0.15,
    "temperature": 0.05,
    "precipitation": 0.10,
    "biomass_model": 0.25,
    "fc_constant": 0.02,
    "stabilization_model": 0.10,
    "decomposition_model": 0.20,
    "co2_constant": 0.001
}


def monte_carlo_carbon_balance(
    ndvi_mean: float,
    clay_fraction: float,
    temperature: float,
    precipitation: float,
    crop_type: str = "generic",
    n_simulations: int = 10000,
    random_seed: int = None
) -> Dict[str, float]:
    """
    Calcula balanço de carbono usando Monte Carlo para propagação de incertezas.
    
    Gera n_simulations cenários aleatórios considerando as incertezas de cada
    variável de entrada e modelo, retornando estatísticas do resultado.
    
    Args:
        ndvi_mean: Valor médio de NDVI
        clay_fraction: Fração de argila (0-1)
        temperature: Temperatura média (°C)
        precipitation: Precipitação anual (mm)
        n_simulations: Número de simulações (padrão: 10000)
        random_seed: Seed para reprodutibilidade (opcional)
    
    Returns:
        dict com valores médios e intervalos de confiança 95%
    """
    if random_seed is not None:
        np.random.seed(random_seed)
    
    results = {
        "biomass": [],
        "carbon_input": [],
        "stabilized_carbon": [],
        "carbon_loss": [],
        "delta_soc": [],
        "co2e": []
    }
    
    for _ in range(n_simulations):
        ndvi_sim = np.random.normal(
            ndvi_mean,
            abs(ndvi_mean * UNCERTAINTIES["ndvi"])
        )
        ndvi_sim = max(0, min(1, ndvi_sim))
        
        clay_sim = np.random.normal(
            clay_fraction,
            abs(clay_fraction * UNCERTAINTIES["clay_fraction"])
        )
        clay_sim = max(0, min(1, clay_sim))
        
        temp_sim = np.random.normal(
            temperature,
            abs(temperature * UNCERTAINTIES["temperature"])
        )
        
        precip_sim = np.random.normal(
            precipitation,
            abs(precipitation * UNCERTAINTIES["precipitation"])
        )
        precip_sim = max(0, precip_sim)
        
        biomass_sim = ndvi_to_biomass(ndvi_sim, crop_type=crop_type)
        carbon_input_sim = biomass_sim * FC
        f_stab_sim = stabilization_factor(clay_sim)
        stabilized_c_sim = carbon_input_sim * f_stab_sim
        
        base_rate = 0.08
        temp_factor = 1 + (temp_sim - 20) * 0.02
        temp_factor = max(temp_factor, 0.7)
        moisture_factor = 1 + (precip_sim - 1000) * 0.0003
        moisture_factor = max(moisture_factor, 0.7)
        losses_sim = stabilized_c_sim * base_rate * temp_factor * moisture_factor
        
        delta_soc_sim = stabilized_c_sim - losses_sim
        co2e_sim = delta_soc_sim * CO2_EQ
        
        results["biomass"].append(biomass_sim)
        results["carbon_input"].append(carbon_input_sim)
        results["stabilized_carbon"].append(stabilized_c_sim)
        results["carbon_loss"].append(losses_sim)
        results["delta_soc"].append(delta_soc_sim)
        results["co2e"].append(co2e_sim)
    
    def calculate_stats(values: list) -> Dict[str, float]:
        mean = np.mean(values)
        std = np.std(values)
        lower = np.percentile(values, 2.5)
        upper = np.percentile(values, 97.5)
        uncertainty_pct = (std / mean * 100) if mean != 0 else 0
        
        return {
            "mean": round(mean, 3),
            "std": round(std, 3),
            "ci_95_lower": round(lower, 3),
            "ci_95_upper": round(upper, 3),
            "uncertainty_pct": round(uncertainty_pct, 1)
        }
    
    return {
        "biomass_t_ha": calculate_stats(results["biomass"]),
        "carbon_input_tC_ha": calculate_stats(results["carbon_input"]),
        "stabilized_carbon_tC_ha": calculate_stats(results["stabilized_carbon"]),
        "carbon_loss_tC_ha": calculate_stats(results["carbon_loss"]),
        "delta_soc_tC_ha": calculate_stats(results["delta_soc"]),
        "co2e_t_ha": calculate_stats(results["co2e"])
    }


def estimate_uncertainty() -> float:
    """
    Retorna incerteza padrão do modelo (±%).
    Mantido para compatibilidade.
    """
    return 0.20
