import ee
from pathlib import Path
from typing import Tuple
from datetime import datetime
import json
import sys

project_root = Path(__file__).parent.parent.parent
service_account_file = project_root / "projeto-agro-481817-146d6c7a93ae.json"

_ee_initialized = False


def _initialize_ee():
    """Inicializa Google Earth Engine com Service Account."""
    global _ee_initialized
    
    if _ee_initialized:
        return
    
    try:
        if service_account_file.exists():
            with open(service_account_file, 'r') as f:
                key_data = json.load(f)
            
            service_account_email = key_data.get('client_email')
            
            if not service_account_email:
                raise Exception("Email da Service Account não encontrado no arquivo JSON")
            
            credentials = ee.ServiceAccountCredentials(
                service_account_email,
                str(service_account_file)
            )
            ee.Initialize(credentials)
            _ee_initialized = True
            print(f"✅ Google Earth Engine inicializado com Service Account: {service_account_email}")
        else:
            try:
                ee.Initialize()
                _ee_initialized = True
                print("✅ Google Earth Engine inicializado com credenciais padrão")
            except Exception as e:
                raise Exception(
                    f"Arquivo de Service Account não encontrado: {service_account_file}\n"
                    f"Erro ao inicializar GEE: {e}"
                )
    except Exception as e:
        raise Exception(f"Erro ao inicializar Google Earth Engine: {e}")


def get_climate_data(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str
) -> Tuple[float, float]:
    """
    Busca temperatura média e precipitação anual via Google Earth Engine (TerraClimate).
    
    Args:
        latitude: Latitude em graus decimais
        longitude: Longitude em graus decimais
        start_date: Data inicial (formato: 'YYYY-MM-DD')
        end_date: Data final (formato: 'YYYY-MM-DD')
    
    Returns:
        Tuple (temperature_celsius, precipitation_mm)
    """
    _initialize_ee()
    
    try:
        terraclimate = ee.ImageCollection("IDAHO_EPSCOR/TERRACLIMATE")
        point = ee.Geometry.Point([longitude, latitude])
        
        start = datetime.strptime(start_date, "%Y-%m-%d")
        end = datetime.strptime(end_date, "%Y-%m-%d")
        
        start_year = start.year
        end_year = end.year
        
        year_start = f"{start_year}-01-01"
        year_end = f"{end_year}-12-31"
        
        print(f"🔍 Buscando dados climáticos para ({latitude}, {longitude}) no período {year_start} a {year_end}")
        
        filtered = terraclimate.filterDate(year_start, year_end)
        
        count = filtered.size().getInfo()
        if count == 0:
            print(f"⚠️  Nenhum dado encontrado no TerraClimate para o período")
            return (22.0, 1200.0)
        
        print(f"✅ Encontrados {count} meses de dados")
        
        temp_max = filtered.select('tmmx').mean()
        temp_min = filtered.select('tmmn').mean()
        precipitation = filtered.select('pr').sum()
        
        temp_max_result = temp_max.reduceRegion(
            reducer=ee.Reducer.first(),
            geometry=point,
            scale=4000,
            maxPixels=1e9
        ).getInfo()
        
        temp_min_result = temp_min.reduceRegion(
            reducer=ee.Reducer.first(),
            geometry=point,
            scale=4000,
            maxPixels=1e9
        ).getInfo()
        
        precip_result = precipitation.reduceRegion(
            reducer=ee.Reducer.first(),
            geometry=point,
            scale=4000,
            maxPixels=1e9
        ).getInfo()
        
        print(f"📊 Resultados brutos - Temp max: {temp_max_result}, Temp min: {temp_min_result}, Precip: {precip_result}")
        
        temp_max_val = temp_max_result.get('tmmx')
        temp_min_val = temp_min_result.get('tmmn')
        precip_val = precip_result.get('pr')
        
        if temp_max_val is not None and temp_min_val is not None:
            temp_mean = (temp_max_val + temp_min_val) / 2.0
            temperature = round(temp_mean / 10.0, 1)
            print(f"✅ Temperatura calculada: {temperature}°C (max: {temp_max_val/10:.1f}°C, min: {temp_min_val/10:.1f}°C)")
        else:
            print(f"⚠️  Valores de temperatura None - max: {temp_max_val}, min: {temp_min_val}")
            temperature = 22.0
        
        if precip_val is not None:
            precipitation = round(precip_val, 0)
            print(f"✅ Precipitação calculada: {precipitation} mm")
        else:
            print(f"⚠️  Valor de precipitação None: {precip_val}")
            precipitation = 1200.0
        
        return (temperature, precipitation)
        
    except Exception as e:
        print(f"❌ Erro ao buscar dados climáticos do GEE: {e}")
        import traceback
        traceback.print_exc()
        return (22.0, 1200.0)

