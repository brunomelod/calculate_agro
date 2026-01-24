#!/usr/bin/env python3
"""
Script para calcular NDVI do Sentinel-2 para uma área específica.
"""
import sys
from pathlib import Path

project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from carbon_core.data_sources import fetch_ndvi_from_sentinel2
from carbon_core.config import SENTINEL_HUB_CLIENT_ID, SENTINEL_HUB_CLIENT_SECRET


def main():
    if not SENTINEL_HUB_CLIENT_ID or not SENTINEL_HUB_CLIENT_SECRET:
        print("❌ Erro: Credenciais do Sentinel Hub não configuradas!")
        print("   Configure SENTINEL_HUB_CLIENT_ID e SENTINEL_HUB_CLIENT_SECRET no arquivo .env")
        sys.exit(1)
    
    print("=" * 60)
    print("CALCULADOR DE NDVI - SENTINEL-2")
    print("=" * 60)
    print()
    
    try:
        latitude = float(input("Latitude (graus decimais, ex: -23.5505): "))
        longitude = float(input("Longitude (graus decimais, ex: -46.6333): "))
        start_date = input("Data inicial (YYYY-MM-DD, ex: 2024-01-01): ")
        end_date = input("Data final (YYYY-MM-DD, ex: 2024-12-31): ")
        
        buffer_size = input("Tamanho do buffer em graus (padrão 0.01 ~1km) [Enter para padrão]: ")
        buffer_size = float(buffer_size) if buffer_size.strip() else 0.01
        
        max_cloud = input("Cobertura máxima de nuvens % (padrão 20) [Enter para padrão]: ")
        max_cloud = int(max_cloud) if max_cloud.strip() else 20
        
        print()
        print("Buscando dados NDVI do Sentinel-2...")
        print("Aguarde, isso pode levar alguns segundos...")
        print()
        
        result = fetch_ndvi_from_sentinel2(
            latitude=latitude,
            longitude=longitude,
            start_date=start_date,
            end_date=end_date,
            client_id=SENTINEL_HUB_CLIENT_ID,
            client_secret=SENTINEL_HUB_CLIENT_SECRET,
            buffer_size=buffer_size,
            max_cloud_coverage=max_cloud
        )
        
        print("=" * 60)
        print("RESULTADOS")
        print("=" * 60)
        print()
        print(f"📍 Localização: ({latitude}, {longitude})")
        print(f"📅 Período: {start_date} a {end_date}")
        print(f"📏 Buffer: {buffer_size} graus (~{buffer_size * 111.32:.2f} km)")
        print(f"☁️  Cobertura de nuvens máxima: {max_cloud}%")
        print()
        print("-" * 60)
        print(f"🌱 NDVI MÉDIO: {result['ndvi_mean']}")
        print("-" * 60)
        print()
        
        if result['ndvi_values']:
            print("Valores de NDVI (amostra):")
            for i, value in enumerate(result['ndvi_values'][:10], 1):
                print(f"  {i}. {value}")
            print()
        
        print("Metadados:")
        metadata = result['metadata']
        print(f"  Fonte: {metadata['source']}")
        print(f"  Resolução: {metadata['resolution_meters']}m")
        print(f"  Dimensões da imagem: {metadata['image_dimensions']['width']}x{metadata['image_dimensions']['height']} pixels")
        print()
        
        print("✅ Cálculo concluído com sucesso!")
        
    except KeyboardInterrupt:
        print("\n\n❌ Operação cancelada pelo usuário.")
        sys.exit(1)
    except ValueError as e:
        print(f"\n❌ Erro de entrada: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Erro ao calcular NDVI: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()





