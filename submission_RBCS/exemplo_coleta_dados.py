"""
Script de Exemplo para Coleta de Dados - Submissão RBCS
========================================================

Este script mostra como executar seu sistema nas 5 áreas de estudo
e salvar os resultados de forma organizada para uso no artigo.

IMPORTANTE: Ajuste as coordenadas e datas conforme suas áreas reais!
"""

import json
import pandas as pd
from datetime import datetime
from carbon_core.carbon_balance import calculate_annual_carbon_balance_from_location
from carbon_core.config import SENTINEL_HUB_CLIENT_ID, SENTINEL_HUB_CLIENT_SECRET


# ============================================================================
# DEFINIÇÃO DAS ÁREAS DE ESTUDO
# ============================================================================

areas_estudo = {
    "Cerrado": {
        "bioma": "Cerrado",
        "estado": "Goiás",
        "latitude": -15.7801,  # AJUSTAR PARA SUA ÁREA REAL
        "longitude": -47.9292,  # AJUSTAR PARA SUA ÁREA REAL
        "descricao": "Área representativa do Cerrado com uso agrícola"
    },
    "Mata_Atlantica": {
        "bioma": "Mata Atlântica",
        "estado": "São Paulo",
        "latitude": -23.5505,  # AJUSTAR PARA SUA ÁREA REAL
        "longitude": -46.6333,  # AJUSTAR PARA SUA ÁREA REAL
        "descricao": "Área representativa da Mata Atlântica"
    },
    "Pampa": {
        "bioma": "Pampa",
        "estado": "Rio Grande do Sul",
        "latitude": -30.0346,  # AJUSTAR PARA SUA ÁREA REAL
        "longitude": -51.2177,  # AJUSTAR PARA SUA ÁREA REAL
        "descricao": "Área representativa do Pampa"
    },
    "Amazonia": {
        "bioma": "Amazônia",
        "estado": "Pará",
        "latitude": -3.7172,  # AJUSTAR PARA SUA ÁREA REAL
        "longitude": -52.2573,  # AJUSTAR PARA SUA ÁREA REAL
        "descricao": "Área representativa da Amazônia"
    },
    "Caatinga": {
        "bioma": "Caatinga",
        "estado": "Bahia",
        "latitude": -12.9714,  # AJUSTAR PARA SUA ÁREA REAL
        "longitude": -38.5014,  # AJUSTAR PARA SUA ÁREA REAL
        "descricao": "Área representativa da Caatinga"
    }
}


# ============================================================================
# PARÂMETROS DE ANÁLISE
# ============================================================================

# Período de análise (ajustar conforme necessário)
START_DATE = "2023-01-01"
END_DATE = "2023-12-31"

# Parâmetros opcionais (deixar None para busca automática)
BUFFER_SIZE = 0.01  # ~1 km
MAX_CLOUD_COVERAGE = 20  # %


# ============================================================================
# FUNÇÃO PARA EXECUTAR ANÁLISE
# ============================================================================

def executar_analise_area(nome_area, dados_area):
    """
    Executa a análise de balanço de carbono para uma área específica.
    """
    print(f"\n{'='*70}")
    print(f"Processando: {nome_area} ({dados_area['bioma']} - {dados_area['estado']})")
    print(f"{'='*70}")
    
    try:
        resultado = calculate_annual_carbon_balance_from_location(
            latitude=dados_area["latitude"],
            longitude=dados_area["longitude"],
            start_date=START_DATE,
            end_date=END_DATE,
            client_id=SENTINEL_HUB_CLIENT_ID,
            client_secret=SENTINEL_HUB_CLIENT_SECRET,
            buffer_size=BUFFER_SIZE,
            max_cloud_coverage=MAX_CLOUD_COVERAGE
        )
        
        # Adicionar metadados
        resultado["area_info"] = dados_area
        resultado["data_analise"] = datetime.now().isoformat()
        
        print(f"✅ Análise concluída com sucesso!")
        print(f"   ΔSOC: {resultado['delta_soc_tC_ha']:.3f} tC/ha/ano")
        print(f"   CO2e: {resultado['co2e_t_ha']:.3f} tCO2/ha/ano")
        
        return resultado
        
    except Exception as e:
        print(f"❌ Erro ao processar {nome_area}: {str(e)}")
        return None


# ============================================================================
# FUNÇÃO PARA SALVAR RESULTADOS
# ============================================================================

def salvar_resultados(resultados, nome_arquivo_base="resultados_rbcs"):
    """
    Salva os resultados em múltiplos formatos.
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # 1. Salvar JSON completo (todos os detalhes)
    arquivo_json = f"{nome_arquivo_base}_{timestamp}.json"
    with open(arquivo_json, 'w', encoding='utf-8') as f:
        json.dump(resultados, f, indent=2, ensure_ascii=False)
    print(f"\n✅ Resultados completos salvos em: {arquivo_json}")
    
    # 2. Criar tabela resumida para o artigo
    dados_tabela = []
    for nome_area, resultado in resultados.items():
        if resultado is not None:
            dados_tabela.append({
                "Bioma": resultado["area_info"]["bioma"],
                "Estado": resultado["area_info"]["estado"],
                "Latitude": resultado["area_info"]["latitude"],
                "Longitude": resultado["area_info"]["longitude"],
                "NDVI_medio": resultado.get("ndvi_metadata", {}).get("ndvi_mean", "N/A"),
                "Argila_%": resultado.get("clay_fraction_used", "N/A") * 100 if resultado.get("clay_fraction_used") else "N/A",
                "Temperatura_C": resultado.get("temperature_used", "N/A"),
                "Precipitacao_mm": resultado.get("precipitation_used", "N/A"),
                "Biomassa_t_ha": resultado.get("biomass_t_ha", "N/A"),
                "C_input_tC_ha": resultado.get("carbon_input_tC_ha", "N/A"),
                "C_stab_tC_ha": resultado.get("stabilized_carbon_tC_ha", "N/A"),
                "C_loss_tC_ha": resultado.get("carbon_loss_tC_ha", "N/A"),
                "ΔSOC_tC_ha_ano": resultado.get("delta_soc_tC_ha", "N/A"),
                "CO2e_t_ha_ano": resultado.get("co2e_t_ha", "N/A"),
                "IC95_inferior": resultado.get("uncertainty", {}).get("ci_95_lower", "N/A"),
                "IC95_superior": resultado.get("uncertainty", {}).get("ci_95_upper", "N/A"),
                "Incerteza_%": resultado.get("uncertainty", {}).get("uncertainty_percent", "N/A")
            })
    
    # Salvar como CSV
    df = pd.DataFrame(dados_tabela)
    arquivo_csv = f"{nome_arquivo_base}_tabela_{timestamp}.csv"
    df.to_csv(arquivo_csv, index=False, encoding='utf-8')
    print(f"✅ Tabela resumida salva em: {arquivo_csv}")
    
    # Salvar como Excel (mais fácil para edição)
    arquivo_excel = f"{nome_arquivo_base}_tabela_{timestamp}.xlsx"
    df.to_excel(arquivo_excel, index=False, engine='openpyxl')
    print(f"✅ Tabela Excel salva em: {arquivo_excel}")
    
    # 3. Criar arquivo de texto formatado para copiar no artigo
    arquivo_txt = f"{nome_arquivo_base}_para_artigo_{timestamp}.txt"
    with open(arquivo_txt, 'w', encoding='utf-8') as f:
        f.write("="*80 + "\n")
        f.write("RESULTADOS PARA INCLUSÃO NO ARTIGO RBCS\n")
        f.write("="*80 + "\n\n")
        
        for nome_area, resultado in resultados.items():
            if resultado is not None:
                f.write(f"\n{nome_area.upper()}\n")
                f.write("-"*80 + "\n")
                f.write(f"Bioma: {resultado['area_info']['bioma']}\n")
                f.write(f"Localização: {resultado['area_info']['latitude']:.4f}°S, ")
                f.write(f"{abs(resultado['area_info']['longitude']):.4f}°W\n")
                f.write(f"NDVI médio: {resultado.get('ndvi_metadata', {}).get('ndvi_mean', 'N/A'):.3f}\n")
                f.write(f"Argila: {resultado.get('clay_fraction_used', 'N/A')*100:.1f}%\n")
                f.write(f"Temperatura: {resultado.get('temperature_used', 'N/A'):.1f}°C\n")
                f.write(f"Precipitação: {resultado.get('precipitation_used', 'N/A'):.0f} mm\n")
                f.write(f"ΔSOC: {resultado.get('delta_soc_tC_ha', 'N/A'):.3f} tC/ha/ano ")
                f.write(f"(IC95: {resultado.get('uncertainty', {}).get('ci_95_lower', 'N/A'):.3f} - ")
                f.write(f"{resultado.get('uncertainty', {}).get('ci_95_upper', 'N/A'):.3f})\n")
                f.write(f"CO2e: {resultado.get('co2e_t_ha', 'N/A'):.3f} tCO2/ha/ano\n")
                f.write(f"Incerteza: ±{resultado.get('uncertainty', {}).get('uncertainty_percent', 'N/A'):.1f}%\n")
    
    print(f"✅ Texto formatado salvo em: {arquivo_txt}")
    
    return df


# ============================================================================
# FUNÇÃO PRINCIPAL
# ============================================================================

def main():
    """
    Função principal que executa todas as análises.
    """
    print("\n" + "="*70)
    print("COLETA DE DADOS PARA SUBMISSÃO RBCS")
    print("="*70)
    print(f"\nPeríodo de análise: {START_DATE} a {END_DATE}")
    print(f"Número de áreas: {len(areas_estudo)}")
    print(f"\nÁreas selecionadas:")
    for nome, dados in areas_estudo.items():
        print(f"  - {nome}: {dados['bioma']} ({dados['estado']})")
    
    # Confirmar execução
    resposta = input("\n⚠️  Deseja continuar com a análise? (s/n): ")
    if resposta.lower() != 's':
        print("❌ Análise cancelada pelo usuário.")
        return
    
    # Executar análises
    resultados = {}
    for nome_area, dados_area in areas_estudo.items():
        resultado = executar_analise_area(nome_area, dados_area)
        resultados[nome_area] = resultado
    
    # Salvar resultados
    print("\n" + "="*70)
    print("SALVANDO RESULTADOS")
    print("="*70)
    df = salvar_resultados(resultados)
    
    # Resumo final
    print("\n" + "="*70)
    print("RESUMO FINAL")
    print("="*70)
    sucessos = sum(1 for r in resultados.values() if r is not None)
    print(f"\n✅ Análises bem-sucedidas: {sucessos}/{len(areas_estudo)}")
    
    if sucessos > 0:
        print("\n📊 Estatísticas gerais:")
        valores_dsoc = [r["delta_soc_tC_ha"] for r in resultados.values() if r is not None]
        print(f"   ΔSOC médio: {sum(valores_dsoc)/len(valores_dsoc):.3f} tC/ha/ano")
        print(f"   ΔSOC mínimo: {min(valores_dsoc):.3f} tC/ha/ano")
        print(f"   ΔSOC máximo: {max(valores_dsoc):.3f} tC/ha/ano")
    
    print("\n" + "="*70)
    print("✅ COLETA DE DADOS CONCLUÍDA!")
    print("="*70)
    print("\nPróximos passos:")
    print("1. Revisar os arquivos gerados")
    print("2. Usar os dados para preencher as tabelas do artigo")
    print("3. Criar as figuras com os resultados")
    print("4. Completar o manuscrito principal")
    print("\n")


# ============================================================================
# EXECUÇÃO
# ============================================================================

if __name__ == "__main__":
    main()


# ============================================================================
# NOTAS IMPORTANTES
# ============================================================================

"""
ANTES DE EXECUTAR:

1. AJUSTAR COORDENADAS
   - Substitua as coordenadas de exemplo pelas suas áreas reais
   - Verifique que as coordenadas estão corretas (latitude negativa no Brasil)

2. AJUSTAR DATAS
   - Defina o período de análise adequado
   - Considere sazonalidade e disponibilidade de dados

3. VERIFICAR CREDENCIAIS
   - Certifique-se que SENTINEL_HUB_CLIENT_ID e CLIENT_SECRET estão configurados
   - Verifique acesso ao Google Earth Engine (se necessário)

4. CLASSIFICAÇÃO DOS SOLOS
   - Após obter os resultados, classificar os solos segundo SiBCS (2018)
   - Adicionar equivalência WRB/Soil Taxonomy
   - Incluir no manuscrito

5. ANÁLISE ESTATÍSTICA
   - Após coletar todos os dados, realizar:
     * ANOVA para comparar biomas
     * Teste de Tukey para grupos
     * Regressão múltipla
     * Análise de sensibilidade

APÓS EXECUTAR:

1. Revisar todos os arquivos gerados
2. Verificar se há erros ou valores anômalos
3. Documentar qualquer problema encontrado
4. Usar os dados para preencher:
   - Tabela 1: Caracterização das áreas
   - Tabela 2: Dados de entrada
   - Tabela 3: Resultados de balanço de carbono
   - Tabela 4: Análise de sensibilidade
5. Criar as figuras:
   - Figura 1: Mapa das áreas
   - Figura 2: Séries temporais de NDVI
   - Figura 3: Balanço de carbono com IC
   - Figura 4: Tornado plot

DICAS:

- Execute área por área primeiro para testar
- Salve resultados intermediários
- Documente qualquer ajuste feito
- Mantenha backup de todos os dados
- Anote observações relevantes para a discussão
"""

