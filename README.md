# Carbon Balance Calculator

Sistema para cálculo de balanço de carbono no solo usando dados reais do Sentinel-2.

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
python run_server.py
```

2. Acesse no navegador:
```
http://localhost:8000
```

3. No mapa:
   - Clique para marcar pontos e formar um polígono
   - Área máxima: 1 hectare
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

- ✅ Seleção de área interativa no mapa (até 1 hectare)
- ✅ Integração com Sentinel-2 para dados NDVI reais
- ✅ Cálculo automático de balanço de carbono
- ✅ Validação de área máxima
- ✅ Interface web responsiva

## API Endpoints

- `GET /` - Interface web
- `POST /api/calculate` - Calcula balanço de carbono
- `GET /api/health` - Health check





