import sys
from pathlib import Path

# Adiciona o diretório raiz do projeto ao sys.path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from carbon_core.carbon_balance import (
    calculate_annual_carbon_balance,
    calculate_annual_carbon_balance_from_location
)


def test_carbon_balance_typical_case():
    result = calculate_annual_carbon_balance(
        ndvi_mean=0.65,
        clay_fraction=0.35,
        temperature=22,
        precipitation=1200
    )

    assert result["delta_soc_tC_ha"] > 0
    assert result["co2e_t_ha"] > 0
    assert result["biomass_t_ha"] > 5
    
    # Mostra os resultados
    print("\n✅ Teste passou!")
    print("\nResultados do cálculo:")
    for key, value in result.items():
        print(f"  {key}: {value}")
    
    return result


def test_carbon_balance_with_real_sentinel2():
    """Teste usando dados reais de NDVI do Sentinel-2"""
    from carbon_core.config import SENTINEL_HUB_CLIENT_ID, SENTINEL_HUB_CLIENT_SECRET
    
    if not SENTINEL_HUB_CLIENT_ID or not SENTINEL_HUB_CLIENT_SECRET:
        print("⚠️  SENTINEL_HUB_CLIENT_ID e SENTINEL_HUB_CLIENT_SECRET não configurados")
        print("   Configure no arquivo .env na raiz do projeto")
        return None
    
    client_id = SENTINEL_HUB_CLIENT_ID
    client_secret = SENTINEL_HUB_CLIENT_SECRET
    
    result = calculate_annual_carbon_balance_from_location(
        latitude=-23.5505,
        longitude=-46.6333,
        start_date="2024-01-01",
        end_date="2024-12-31",
        clay_fraction=0.35,
        temperature=22,
        precipitation=1200,
        client_id=client_id,
        client_secret=client_secret
    )
    
    print("\n✅ Teste com dados reais do Sentinel-2 passou!")
    print("\nResultados:")
    for key, value in result.items():
        if key not in ["ndvi_timeseries"]:
            print(f"  {key}: {value}")
    
    assert result["delta_soc_tC_ha"] > 0
    assert "ndvi_metadata" in result
    
    return result


if __name__ == "__main__":
    try:
        result = test_carbon_balance_typical_case()
        print("\n✅ Todos os testes passaram!")
    except AssertionError as e:
        print(f"\n❌ Teste falhou: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Erro durante o teste: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)