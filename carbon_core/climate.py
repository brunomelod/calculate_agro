"""
Clima mensal para o RothC.

O RothC precisa de 12 valores mensais de temperatura (°C), precipitação (mm)
e evapotranspiração potencial (mm). Quando o usuário informa só médias anuais,
montamos uma série mensal: se houver climatologia do TerraClimate, ela é
deslocada/escalada para bater com os valores informados; senão usamos meses
uniformes com PET de Thornthwaite.
"""
from typing import Dict, List, Optional

import numpy as np

MONTH_DAYS = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])


def thornthwaite_pet(temp_monthly, latitude: float = -15.0) -> np.ndarray:
    """PET mensal (mm) por Thornthwaite (1948), com correção de fotoperíodo."""
    t = np.maximum(np.asarray(temp_monthly, dtype=float), 0.0)
    heat_index = np.sum((t / 5.0) ** 1.514)
    if heat_index <= 0:
        return np.zeros(12)
    a = 6.75e-7 * heat_index ** 3 - 7.71e-5 * heat_index ** 2 + 1.792e-2 * heat_index + 0.49239
    pet = 16.0 * (10.0 * t / heat_index) ** a

    # duração do dia no dia 15 de cada mês
    doy = np.cumsum(MONTH_DAYS) - MONTH_DAYS / 2.0
    decl = 0.409 * np.sin(2 * np.pi * doy / 365.0 - 1.39)
    lat = np.radians(latitude)
    ws = np.arccos(np.clip(-np.tan(lat) * np.tan(decl), -1.0, 1.0))
    day_length = 24.0 / np.pi * ws
    return pet * (day_length / 12.0) * (MONTH_DAYS / 30.0)


def build_monthly_climate(
    temperature: Optional[float] = None,
    precipitation: Optional[float] = None,
    monthly: Optional[Dict[str, List[float]]] = None,
    latitude: float = -15.0,
) -> Dict[str, list]:
    """
    Retorna {"temp": [12], "precip": [12], "pet": [12], "source": str}.

    - monthly: climatologia do TerraClimate {"temp","precip","pet"} (opcional)
    - temperature / precipitation: valores anuais informados pelo usuário
      (sobrepõem a climatologia, mantendo a sazonalidade quando existir)
    """
    if monthly:
        temp = np.asarray(monthly["temp"], dtype=float)
        precip = np.asarray(monthly["precip"], dtype=float)
        pet = np.asarray(monthly["pet"], dtype=float)
        source = "terraclimate"
        if temperature is not None:
            temp = temp + (float(temperature) - temp.mean())
            pet = thornthwaite_pet(temp, latitude) * (pet.sum() / max(thornthwaite_pet(np.asarray(monthly["temp"]), latitude).sum(), 1e-6))
            source = "terraclimate+manual"
        if precipitation is not None:
            total = precip.sum()
            precip = precip * (float(precipitation) / total) if total > 0 else np.full(12, float(precipitation) / 12.0)
            source = "terraclimate+manual"
    else:
        t = 22.0 if temperature is None else float(temperature)
        p = 1200.0 if precipitation is None else float(precipitation)
        temp = np.full(12, t)
        precip = np.full(12, p / 12.0)
        pet = thornthwaite_pet(temp, latitude)
        source = "manual" if (temperature is not None and precipitation is not None) else "default"

    return {
        "temp": [round(float(v), 2) for v in temp],
        "precip": [round(float(v), 1) for v in precip],
        "pet": [round(float(v), 1) for v in pet],
        "source": source,
    }


def annual_summary(climate: Dict[str, list]) -> Dict[str, float]:
    return {
        "temperature": round(float(np.mean(climate["temp"])), 1),
        "precipitation": round(float(np.sum(climate["precip"])), 0),
        "pet": round(float(np.sum(climate["pet"])), 0),
    }
