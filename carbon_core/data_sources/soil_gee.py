import ee
from pathlib import Path
from typing import Optional
import sys

project_root = Path(__file__).parent.parent.parent
service_account_file = project_root / "projeto-agro-481817-7e9c2f00946b.json"

_ee_initialized = False


def _initialize_ee():
    """Inicializa Google Earth Engine com Service Account."""
    global _ee_initialized
    
    if _ee_initialized:
        return
    
    try:
        if service_account_file.exists():
            credentials = ee.ServiceAccountCredentials(
                None,
                str(service_account_file)
            )
            ee.Initialize(credentials)
            _ee_initialized = True
        else:
            try:
                ee.Initialize()
                _ee_initialized = True
            except Exception as e:
                raise Exception(
                    f"Arquivo de Service Account não encontrado: {service_account_file}\n"
                    f"Erro ao inicializar GEE: {e}"
                )
    except Exception as e:
        raise Exception(f"Erro ao inicializar Google Earth Engine: {e}")


def get_clay_fraction(
    latitude: float,
    longitude: float,
    depth: str = "0-5cm"
) -> float:
    """
    Busca fração de argila do solo via Google Earth Engine (SoilGrids).
    
    Args:
        latitude: Latitude em graus decimais
        longitude: Longitude em graus decimais
        depth: Profundidade do solo (padrão: "0-5cm")
               Opções: "0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm"
    
    Returns:
        Fração de argila (0-1), onde 0.35 = 35%
    """
    _initialize_ee()
    
    try:
        clay_image = ee.Image("projects/soilgrids-isric/clay_mean")
        point = ee.Geometry.Point([longitude, latitude])
        depth_band = f"clay_{depth}_mean"
        
        result = clay_image.select(depth_band).reduceRegion(
            reducer=ee.Reducer.first(),
            geometry=point,
            scale=250,
            maxPixels=1e9
        ).getInfo()
        
        clay_value = result.get(depth_band)
        
        print(f"🔍 Valor bruto de argila do SoilGrids: {clay_value}")
        
        if clay_value is not None:
            if clay_value > 100:
                clay_fraction = round(clay_value / 100.0, 3)
            elif clay_value > 1.0:
                clay_fraction = round(clay_value / 100.0, 3)
            else:
                clay_fraction = round(clay_value, 3)
            
            clay_fraction = max(0.0, min(1.0, clay_fraction))
            print(f"✅ Fração de argila calculada: {clay_fraction} ({clay_fraction*100:.1f}%)")
            return clay_fraction
        else:
            print(f"⚠️  Valor de argila None, usando padrão 0.35")
            return 0.35
            
    except Exception as e:
        print(f"⚠️  Erro ao buscar dados de solo do GEE: {e}")
        return 0.35

