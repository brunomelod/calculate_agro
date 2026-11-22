import ee
from pathlib import Path
from typing import Optional
import json
import sys

project_root = Path(__file__).parent.parent.parent
import os
from .. import config as _config  # noqa: F401  (garante que o .env foi carregado)
# Caminho da chave da Service Account do Earth Engine (configurável no .env)
service_account_file = Path(os.getenv(
    "GEE_SERVICE_ACCOUNT_FILE",
    str(project_root / "projeto-agro-481817-146d6c7a93ae.json"),
))
if not service_account_file.is_absolute():
    service_account_file = project_root / service_account_file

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
            # SoilGrids geralmente entrega:
            # - g/kg (0-1000): ex. 251 => 25.1% => 0.251
            # - ou % (0-100): ex. 25.1 => 0.251
            # - ou fração (0-1)
            if clay_value > 100:
                # assume g/kg
                clay_fraction = clay_value / 1000.0
            elif clay_value > 1.0:
                # assume %
                clay_fraction = clay_value / 100.0
            else:
                clay_fraction = clay_value

            clay_fraction = round(float(clay_fraction), 3)
            
            clay_fraction = max(0.0, min(1.0, clay_fraction))
            print(f"✅ Fração de argila calculada: {clay_fraction} ({clay_fraction*100:.1f}%)")
            return clay_fraction
        else:
            print(f"⚠️  Valor de argila None, usando padrão 0.35")
            return 0.35
            
    except Exception as e:
        print(f"⚠️  Erro ao buscar dados de solo do GEE: {e}")
        return 0.35



_DEPTHS_0_30 = (("0-5cm", 5.0), ("5-15cm", 10.0), ("15-30cm", 15.0))


def get_soil_properties(latitude: float, longitude: float) -> dict:
    """
    Propriedades do solo na camada 0-30 cm (SoilGrids 250 m), em uma chamada:
      - clay_fraction: argila média ponderada pela espessura (0-1)
      - soc_stock_tC_ha: estoque de C orgânico 0-30 cm (tC/ha)

    Estoque = Σ COS(g/kg) * densidade(g/cm³) * espessura(cm) * 0.1
    (unidades SoilGrids: soc em dg/kg, bdod em cg/cm³, clay em g/kg).
    Levanta exceção se o ponto não tiver dado (ex.: água, área urbana).
    """
    _initialize_ee()
    point = ee.Geometry.Point([longitude, latitude])

    bands = []
    for name in ("clay", "soc", "bdod"):
        img = ee.Image(f"projects/soilgrids-isric/{name}_mean")
        bands.append(img.select([f"{name}_{d}_mean" for d, _ in _DEPTHS_0_30]))
    values = ee.Image.cat(bands).reduceRegion(
        reducer=ee.Reducer.first(), geometry=point, scale=250, maxPixels=1e9
    ).getInfo() or {}

    clay_sum = soc_stock = thickness = 0.0
    for depth, thick in _DEPTHS_0_30:
        clay = values.get(f"clay_{depth}_mean")
        soc = values.get(f"soc_{depth}_mean")
        bd = values.get(f"bdod_{depth}_mean")
        if clay is None or soc is None or bd is None or bd <= 0:
            raise ValueError(f"SoilGrids sem dados para {latitude:.4f}, {longitude:.4f} ({depth})")
        clay_sum += (clay / 1000.0) * thick
        soc_stock += (soc / 10.0) * (bd / 100.0) * thick * 0.1
        thickness += thick

    return {
        "clay_fraction": round(clay_sum / thickness, 3),
        "soc_stock_tC_ha": round(soc_stock, 1),
        "source": "soilgrids_250m",
    }
