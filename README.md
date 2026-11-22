# Carbon Balance Calculator

Sistema para cálculo de balanço de carbono no solo usando dados reais do Sentinel-2.

## Documentação

- **Guia completo (uso + metodologia + dados + modos Centro/Tiles)**: `docs/GUIA_DE_USO_E_METODOLOGIA.txt`

## Estrutura do Projeto

```
project-agro/
├── carbon_core/          # Módulo principal de cálculo
│   ├── data_sources/     # Integração com Sentinel-2
│   └── ...
├── api/                  # Backend FastAPI
│   ├── app.py           # Aplicação principal
│   └── utils.py         # Utilitários (cálculo de área)
├── web/                  # Frontend
│   ├── index.html       # Interface web
│   └── static/          # CSS e JavaScript
└── .env                  # Credenciais (não commitado)
```

## Modelo (v3 — cobertura nacional)

- **Motor:** RothC-26.3 mensal, camada 0–30 cm (`carbon_core/rothc.py`), vetorizado em numpy.
- **Estoque inicial e argila:** **MapBiomas Solo** (Coleção 3, 30 m, 0–30 cm) no Brasil; SoilGrids 250 m fora do Brasil ou onde o MapBiomas não tem solo mapeado; ou laudo de laboratório informado pelo usuário.
- **Entrada de C:** biomassa aérea (NDVI) → palhada + raízes + rizodeposição, por cultura (`carbon_core/management.py`). Sistemas: soja + milho safrinha, **soja + trigo**, **arroz irrigado**, **ILP/ILPF**, **eucalipto**, pastagem e culturas anuais/perenes.
- **NDVI:** Sentinel-2 (Copernicus); meses sem imagem limpa são completados com **Landsat 8/9** (Earth Engine) — essencial na Amazônia e no litoral.
- **Bioma:** IBGE (Biomas 1:250.000, serviço WFS); se o IBGE não responder, ecorregião RESOLVE (aproximado).
- **Regime climático (IPCC 2019, Vol. 4):** tropical (≥ 18 °C) ou temperado quente (Sul, < 18 °C), seco/úmido, e tropical de altitude (> 1000 m). Fatores de preparo e insumo da Tab. 5.5 (atualizada) por regime.
- **Manejo:** preparo (convencional / cultivo mínimo / plantio direto), plantas de cobertura e adubação orgânica; **condição da pastagem** (nominal, pastejo intenso, severamente degradada, melhorada — IPCC Tab. 6.2). Arroz irrigado: decomposição × 0,2 nos meses alagados (Shirato & Yokozawa, 2005), sem fatores de preparo; metano não incluído.
- **Histórico de uso da terra:** MapBiomas Coleção 11 (1985–2025, 30 m) define o estado inicial do solo (`carbon_core/land_use.py`). O histórico é simulado ano a ano e, por linearidade do RothC, a contribuição do passado é ajustada para reproduzir exatamente o estoque medido — áreas abertas há poucos anos ainda perdem o carbono herdado da vegetação nativa. Uso agropecuário já em 1985 = abertura assumida 15 anos antes.
- **Clima:** climatologia mensal do TerraClimate (temperatura, chuva, evapotranspiração) no período analisado.
- **Cenários:** compara o manejo atual com um manejo alternativo a partir do mesmo estado inicial (padrão 20 anos) → carbono adicional da mudança de prática.
- **Incerteza:** Monte Carlo vetorizado (2.000 amostras) — inclusive para o ganho do cenário.
- O ΔSOC **pode ser negativo** (perda de carbono), diferente da versão anterior.
- **Dados do produtor (opcionais):** produtividade (sc/ha ou t/ha, por safra) substitui o NDVI no cálculo da palhada; laudo de solo (MO ou C, profundidade, densidade) vira estoque de C 0–30 cm.

### Calibração por bioma

O Cerrado é o único bioma calibrado com experimentos de longa duração (abaixo). Os demais usam o `K_SCALE` do Cerrado (as taxas do RothC já respondem ao clima local), marcados como **"proxy"**: a incerteza das taxas de decomposição no Monte Carlo sobe de 15% para 30% e o resultado traz um aviso.

Para calibrar outro bioma, lance áreas de vegetação nativa com estoque medido em `carbon_core/calibration/data/biomes_reference_sites.csv` (instruções no cabeçalho) e rode:

```bash
python -m carbon_core.calibration.biomes --fetch   # clima TerraClimate dos locais (cache)
python -m carbon_core.calibration.biomes           # ajusta K_SCALE por bioma (mediana, mín. 3 áreas) e grava params.json
```

O ajuste genérico reproduz o `K_SCALE` do Cerrado com os mesmos dados (teste `test_biome_fit_recovers_cerrado_k_scale`).

### Calibração para o Cerrado

`python -m carbon_core.calibration.cerrado` ajusta o RothC com dados de campo publicados e grava `carbon_core/calibration/params.json` (lido automaticamente pelo modelo).

- **Dados:** Corbeels et al. (2016), *Sci. Rep.* 6:21450 — Cerrado nativo, preparo convencional e 14 talhões em plantio direto (1–21 anos) em Rio Verde e Montividiu (GO), em `carbon_core/calibration/data/`.
- **Ajustado:** 1 parâmetro (`K_SCALE`, velocidade de decomposição) para que o Cerrado nativo fique em equilíbrio com o estoque medido. Resultado: **0,60** — o RothC padrão decompõe ~1,7× mais rápido que o observado no Cerrado.
- **Validação independente** (14 talhões de plantio direto, não usados no ajuste): RMSE de ~5 tC/ha (~10%), contra ~24 tC/ha do RothC padrão.
- **Clima e argila da calibração:** TerraClimate 1991–2011 e SoilGrids nas coordenadas do artigo (cache em `data/`; `--fetch` atualiza via Earth Engine).
- **Limitações:** argila por talhão não publicada no texto (usada a do SoilGrids, ~38%); estoques de 0–40 cm convertidos para 0–30 cm (fração 0,79, sensibilidade 0,75–0,83); o modelo superestima a perda sob preparo convencional antigo (verificação: 37,5 vs 49 tC/ha). Novos experimentos podem ser adicionados ao CSV para ampliar a calibração.

> Estimativa indicativa (pré-diagnóstico / monitoramento). Os parâmetros em `management.py` e `uncertainty.py` devem ser calibrados com dados de campo antes de uso para certificação.

### Testes

```bash
pip install pytest fastapi httpx
python -m pytest carbon_core/tests -q    # 60 testes (modelo, API e cobertura nacional)
```

## Instalação

1. Instale as dependências:
```bash
pip install -r requirements.txt
```

2. Configure as credenciais do Sentinel Hub no arquivo `.env`:
```
SENTINEL_HUB_CLIENT_ID=seu_client_id
SENTINEL_HUB_CLIENT_SECRET=seu_client_secret
```

## Uso

### Interface Web

1. Inicie o servidor:
```bash
PORT=8000 /usr/bin/python3 run_server.py
```

> Dica: para hot-reload (se suportado no seu ambiente): `UVICORN_RELOAD=1`

2. Acesse no navegador:
```
http://localhost:8000
```

3. No mapa:
   - Clique para marcar pontos e formar um polígono
   - Selecione a **Cultura** (parametriza NDVI → biomassa)
   - Selecione o **Modo de Análise**:
     - **Rápido (Centro)**: 1 ponto (centroide)
     - **Robusto (Tiles)**: vários tiles dentro do polígono + mapa
   - Preencha os dados do formulário
   - Clique em "Calcular Balanço de Carbono"

### Uso Programático

```python
from carbon_core.carbon_balance import calculate_annual_carbon_balance_from_location
from carbon_core.config import SENTINEL_HUB_CLIENT_ID, SENTINEL_HUB_CLIENT_SECRET

result = calculate_annual_carbon_balance_from_location(
    latitude=-23.5505,
    longitude=-46.6333,
    start_date="2024-01-01",
    end_date="2024-12-31",
    clay_fraction=0.35,
    temperature=22,
    precipitation=1200,
    client_id=SENTINEL_HUB_CLIENT_ID,
    client_secret=SENTINEL_HUB_CLIENT_SECRET
)
```

## Funcionalidades

- ✅ Seleção de área interativa no mapa
- ✅ Integração com Sentinel-2 para dados NDVI reais
- ✅ Cálculo automático de balanço de carbono
- ✅ Seleção de cultura para parametrização do modelo (heurístico inicial)
- ✅ Modos de análise: **Centro** (rápido) e **Tiles** (robusto + mapa)
- ✅ Validação de área máxima
- ✅ Interface web responsiva

## API Endpoints

- `GET /` - Interface web
- `POST /api/calculate` - Calcula balanço de carbono
- `GET /api/health` - Health check





