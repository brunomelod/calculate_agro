# Roteiro de estudo — dominar a ciência do CarbonBalance

Objetivo: conseguir explicar, **sem consulta e em inglês**, cada decisão científica do
projeto para um orientador ou uma banca. 8 semanas, ~5 h por semana.

Como estudar cada semana:
1. Leia o conceito (resumo aqui + a leitura indicada).
2. Abra o código indicado e encontre onde o conceito está implementado.
3. Faça o exercício.
4. Responda em voz alta, em inglês, as perguntas da semana (respostas-modelo no fim).

> As referências bibliográficas foram citadas de memória: confira autor, ano e revista
> antes de usá-las no artigo.

---

## Semana 1 — Carbono no solo: o básico

**Conceitos**
- **SOC** (soil organic carbon): carbono da matéria orgânica do solo. **MO ≈ C × 1,724** (fator de van Bemmelen).
- **Estoque** (tC/ha) = teor de C (g/kg) × densidade do solo (g/cm³) × espessura (cm) × 0,1.
  Ex.: 20 g/kg × 1,2 g/cm³ × 30 cm × 0,1 = **72 tC/ha**.
- **Por que 0–30 cm:** é a camada padrão do IPCC e onde o manejo age mais rápido.
- **tC → tCO₂e:** × 44/12 = **3,67** (massa do CO₂ / massa do C).
- **Balanço** = entrada de C (palhada, raízes, exsudatos) − saída (respiração/decomposição).
- **Saturação:** a fração mineral (argila + silte) protege uma quantidade limitada de C;
  solos argilosos guardam mais.

**No código:** `carbon_core/soil_lab.py` (laudo → estoque), `constants.py` (3,67),
`carbon_balance.py` (capacidade de saturação: 32,5 g C/kg de argila).

**Exercício:** calcule à mão o estoque de um laudo com MO = 3,0%, densidade 1,25, 0–20 cm.
Depois rode `soc_stock_from_lab(3.0, "mo_pct", 20, 1.25, 0.4)` e compare. Por que o código
extrapola de 0–20 para 0–30 cm assumindo 80% da concentração abaixo de 20 cm?

**Leitura:** Paustian et al. (2016), "Climate-smart soils", *Nature*.

---

## Semana 2 — O modelo RothC

**Conceitos**
- Modelo de Rothamsted (Coleman & Jenkinson), passo **mensal**, 5 compartimentos:

| Compartimento | O que é | Taxa k (ano⁻¹) | Tempo médio |
|---|---|---|---|
| DPM | material vegetal decomponível | 10 | ~1 mês |
| RPM | material vegetal resistente | 0,3 | ~3 anos |
| BIO | biomassa microbiana | 0,66 | ~1,5 ano |
| HUM | matéria orgânica humificada | 0,02 | ~50 anos |
| IOM | inerte | 0 | — |

- **Decomposição mensal:** C restante = C × e^(−a·b·c·k/12).
  - **a** = temperatura: 47,91 / (1 + e^(106,06/(T+18,27)))
  - **b** = umidade: déficit hídrico acumulado (TSMD) com chuva − 0,75 × PET; b cai de 1 para 0,2 quando o solo seca.
  - **c** = cobertura: 0,6 com planta viva, 1,0 com solo descoberto.
- **Partição pela argila:** do que se decompõe, parte vira CO₂ e parte vira BIO (46%) e HUM (54%).
  Razão CO₂/(BIO+HUM) = 1,67 × (1,85 + 1,60·e^(−0,0786·argila%)). **Mais argila → menos CO₂ → mais C retido.**
- **DPM/RPM** (qualidade do resíduo): 1,44 lavouras; 0,67 pastagem/campo; 0,25 floresta.
- **IOM** (Falloon et al., 1998) = 0,049 × SOC^1,139.
- **Equilíbrio:** estoque em que entrada = saída. No código, os 12 meses viram um mapa anual
  P(ano+1) = A·P + b, e o equilíbrio é **P\* = (I − A)⁻¹ b**.

**No código:** `carbon_core/rothc.py` — `temperature_modifier`, `moisture_modifier`,
`clay_partition`, `_monthly_matrices`, `annual_map`, `equilibrium_pools`.

**Exercício:** rode `temperature_modifier([15, 25, 30])` e explique por que o solo tropical
decompõe mais rápido que o temperado. Depois mude a argila de 15% para 50% em `clay_partition`
e explique o efeito.

**Leitura:** Coleman & Jenkinson, *RothC-26.3 — A model for the turnover of carbon in soil*
(manual do modelo, Rothamsted).

---

## Semana 3 — Entradas de carbono (de onde vem o C)

**Conceitos**
- **Biomassa aérea** por dois caminhos:
  - **Produtividade informada** (preferível): MS colhida = produção × fração de matéria seca;
    biomassa = MS colhida / **índice de colheita (IC)**.
  - **NDVI** (quando não há produtividade): relação linear heurística por cultura —
    **é a parte mais fraca do modelo** e tem 25% de incerteza.
- **Entradas** (× 0,45 de C na matéria seca):
  - palhada = biomassa × (1 − IC) × retenção
  - raízes = biomassa × razão raiz:parte aérea
  - exsudatos (rizodeposição) = 65% do C das raízes (Bolinder et al., 2007)
- **Soja + milho:** cada safra com seus parâmetros, somadas.

**No código:** `carbon_core/management.py` (`CROPS`, `carbon_inputs`, `biomass_from_yield`),
`carbon_core/biomass.py` (NDVI → biomassa).

**Exercício:** 65 sc/ha de soja = quanto em t/ha? Quanto de biomassa e de entrada de C?
Confira com `biomass_from_yield("soybean", 3.9)`.

**Pergunta para pensar:** por que um IC alto (ex.: cana, 0,75) significa menos carbono voltando ao solo?

---

## Semana 4 — Fatores do IPCC e como entram no RothC

**Conceitos**
- **IPCC Tier 1** (2019 Refinement, Vol. 4, Cap. 5): estoque = referência × F_LU × F_MG × F_I.
  - **F_MG** (preparo): convencional 1,00; cultivo mínimo 1,04–1,05; plantio direto 1,04 (seco) / 1,10 (úmido).
  - **F_I** (insumos): médio 1,00; alto (cobertura) 1,04/1,11; alto com esterco 1,37/1,44.
  - **Regimes:** tropical (≥ 18 °C), temperado quente (< 18 °C, Sul), tropical de altitude (> 1000 m);
    seco/úmido pela chuva (tropical) ou chuva × PET (temperado).
  - **Pastagem** (Cap. 6, Tab. 6.2): nominal 1,0; pastejo intenso 0,90; severamente degradada 0,70; melhorada 1,17 (tropical).
- **A ideia central do projeto (decore isto):** no RothC, o estoque de equilíbrio é
  **proporcional à entrada** e **inversamente proporcional à taxa de decomposição**. Então:
  - preparo → multiplica a taxa por **1/F_MG**;
  - insumo → multiplica a entrada por **F_I**.
  Assim o equilíbrio do modelo reproduz as razões do IPCC, e o RothC acrescenta o que o IPCC
  não tem: **a dinâmica no tempo, o clima local e o nível absoluto**.
- **Arroz irrigado:** decomposição × 0,2 nos meses alagados (Shirato & Yokozawa, 2005); o IPCC
  não aplica F_MG/F_I a arroz inundado. Metano não incluído.

**No código:** `management.py` — `F_TILLAGE_BY_REGIME`, `F_INPUT_BY_REGIME`, `F_PASTURE`,
`climate_regime`, `management_factors`.

**Exercício:** prove em uma linha por que estoque ∝ entrada/taxa no equilíbrio de um
compartimento simples (dC/dt = I − kC → C\* = I/k).

---

## Semana 5 — Calibração e validação (a parte mais cobrada)

**Conceitos**
- **Dados:** Corbeels et al. (2016), *Scientific Reports* 6:21450 — Rio Verde e Montividiu (GO):
  Cerrado nativo, preparo convencional e 14 talhões em plantio direto (1 a 21 anos).
- **O que foi ajustado:** **1 parâmetro**, K_SCALE (multiplica todas as taxas), para que o
  Cerrado nativo fique em equilíbrio com o estoque medido. Resultado **0,602**: o RothC padrão
  decompõe ~1,7× mais rápido que o observado.
- **Validação independente:** os 14 talhões de plantio direto **não entraram no ajuste**.
  RMSE **5,26 tC/ha (9,7%)**, viés −2,24; RothC sem calibração: RMSE 24,3.
- **Escolhas e sensibilidade:**
  - estoques de 0–40 cm convertidos para 0–30 cm (fração 0,79; testado 0,75–0,83);
  - 10 anos de preparo convencional antes do plantio direto (testado 7–15);
  - argila do SoilGrids (~38%), porque o artigo não publica argila por talhão.
- **Teste rejeitado:** ajustar um 2º parâmetro para o preparo convencional deu um resultado
  fisicamente incoerente (convencional decompondo mais devagar que plantio direto) → descartado.
  **Isso mostra maturidade científica — cite na entrevista.**
- **Limitação conhecida:** o modelo superestima a perda sob preparo convencional antigo
  (37,5 vs 49 tC/ha medidos).
- **Termos:** RMSE (erro típico), viés (erro sistemático), sobreajuste (*overfitting*),
  equifinalidade (vários parâmetros dando o mesmo ajuste).

**No código:** `carbon_core/calibration/cerrado.py`, `params.json`,
`calibration/biomes.py` (ajuste genérico por bioma).

**Exercício:** rode `python -m carbon_core.calibration.cerrado` e leia o relatório inteiro.
Explique cada linha.

---

## Semana 6 — Estado inicial e histórico de uso da terra (sua contribuição original)

**Conceitos**
- **Problema da inicialização:** o modelo precisa saber como o carbono atual está distribuído
  entre os compartimentos. O padrão (*spin-up*) assume equilíbrio, o que é falso em áreas
  desmatadas recentemente.
- **Solução do projeto:** simula o histórico ano a ano com o MapBiomas (1985–2025).
  Como o RothC é **linear nas entradas**: compartimentos = s · P_passado + P_atual.
  P_atual vem do manejo atual (conhecido); escolhe-se **s** para que o total bata com o
  estoque medido. Resultado: uma área aberta há 2 anos perde mais que uma aberta há 25.
- **Suposição:** uso agropecuário já em 1985 → abertura assumida 15 anos antes (anos 1970).
- **Antes de chamar de inédito**, revise a literatura de inicialização do RothC
  (ex.: Weihermüller et al., 2013; abordagens de *inverse spin-up*).

**No código:** `carbon_core/land_use.py` (`summarize`, `build_phases`),
`rothc.py` (`history_pools`), testes em `tests/test_national.py`.

**Exercício:** rode o teste `test_more_recent_conversion_loses_more_carbon` e explique por que
a ordem dos resultados faz sentido físico.

---

## Semana 7 — Incerteza (Monte Carlo)

**Conceitos**
- **2.000 simulações**, cada uma sorteando as entradas dentro da sua incerteza:
  NDVI 10%, NDVI→biomassa 25%, produtividade→biomassa 10%, parâmetros de entrada 20%,
  argila 15%, temperatura ±1 °C, chuva 10%, estoque de mapa 25% (laudo: 10%),
  taxas de decomposição 15% (30% em bioma não calibrado).
- **IC 95%** = percentis 2,5 e 97,5 dos resultados.
- **Vetorizado:** todas as amostras rodam juntas em numpy (milissegundos).
- **Limitação:** as incertezas são tratadas como independentes e os desvios são estimados,
  não medidos — um revisor vai apontar isso.

**No código:** `carbon_core/uncertainty.py`.

**Pergunta para pensar:** por que informar o laudo de solo estreita mais o intervalo que informar a produtividade?

---

## Semana 8 — Dados e sensoriamento remoto

**Conceitos**
- **NDVI** = (NIR − Red)/(NIR + Red); no Sentinel-2, bandas B08 e B04. Máscara de nuvem pela
  classificação SCL. Média das médias mensais (para não pesar meses com mais imagens).
- **Landsat 8/9** completa os meses nublados (bits de nuvem do QA_PIXEL).
- **MapBiomas Solo** (30 m, Brasil) vs **SoilGrids** (250 m, global): resolução e erro em escala de talhão.
- **TerraClimate:** temperatura, chuva e PET mensais, ~4 km; climatologia de 10 anos.
- **Bioma:** IBGE 1:250.000, por consulta WFS.
- **Problemas de escala:** um ponto de 30 m representa um talhão de 100 ha?

**No código:** `carbon_core/data_sources/` (`sentinel.py`, `landsat_gee.py`,
`mapbiomas_gee.py`, `climate_gee.py`, `ibge.py`).

---

## Limitações — saiba listar de cabeça

1. Calibração com experimentos só no **Cerrado** (um estudo, dois locais).
2. **NDVI → biomassa** heurístico, não calibrado.
3. **Pastagem:** entradas de C provavelmente altas (razão raiz:parte aérea de estoque usada como produção anual).
4. Superestima a perda sob **preparo convencional antigo**.
5. Incertezas assumidas independentes; desvios estimados.
6. **Metano** do arroz e **N₂O** não incluídos — é balanço de C do solo, não de GEE total.
7. Ponto representativo vs variabilidade dentro do talhão (o modo por zonas ameniza).
8. Não serve para certificação de crédito de carbono sem amostragem de solo.

---

## Perguntas de entrevista (treine em voz alta)

**1. "Tell me about your project in two minutes."**
> I built CarbonBalance, a tool that estimates the annual soil carbon balance of a farm field in
> Brazil and simulates how much extra carbon a management change would store. It combines
> Sentinel-2 and Landsat imagery, MapBiomas soil and land-use maps, and TerraClimate climate data
> with the RothC model. I calibrated RothC with published long-term experiments in the Cerrado,
> which reduced the validation error from 24 to about 5 tC/ha, around 10%, on fields not used in
> the calibration. It also uses 40 years of land-use history to initialize the soil carbon pools,
> and it reports 95% confidence intervals from Monte Carlo simulations.

**2. "Why RothC and not DayCent or Century?"**
> RothC needs few inputs — monthly climate, clay, carbon inputs — which fits a tool that works
> from public data at national scale. DayCent simulates nitrogen and plant growth, which is
> powerful but needs much more site data. A comparison with DayCent would be a natural next step.
*(Na CSU isso é essencial: o DayCent foi desenvolvido lá. Mostre respeito e interesse.)*

**3. "How did you calibrate the model? Isn't one parameter too simple?"**
> I fitted a single decomposition-rate multiplier so that native Cerrado vegetation is at
> equilibrium with the measured stock, and validated on 14 independent no-till fields. With few
> observations, one parameter avoids overfitting. I tested a second parameter for conventional
> tillage, but it produced a physically inconsistent result, so I rejected it.

**4. "How do you know your validation is independent?"**
> The no-till fields were never used in the fit — only the native vegetation stock was.

**5. "What is the weakest part of your model?"**
> The conversion from NDVI to biomass. It's heuristic and has the largest uncertainty. That's why
> the tool lets farmers enter their yield, which replaces the NDVI estimate.

**6. "How do you translate IPCC factors into RothC?"**
> At equilibrium, RothC's stock is proportional to inputs and inversely proportional to the
> decomposition rate. So I divide the rate by the tillage factor and multiply the inputs by the
> input factor. The model's equilibrium then reproduces the IPCC ratios, while RothC adds the
> time dynamics and the local climate.

**7. "How do you initialize the carbon pools?"**
> Instead of assuming equilibrium, I simulate the land-use history from MapBiomas since 1985.
> Because RothC is linear in its inputs, I scale the contribution of the past phases so the
> total matches the measured stock. Recently cleared areas then keep losing inherited carbon.

**8. "How do you handle uncertainty?"**
> Monte Carlo with 2,000 samples over satellite, soil, climate and parameter uncertainties,
> reporting the 2.5th and 97.5th percentiles.

**9. "Can this be used for carbon credits?"**
> Not directly. Certification protocols require soil sampling and third-party verification.
> It's a screening and planning tool to decide where sampling and investment are worthwhile.

**10. "What would you do in your PhD?"**
> Extend and validate the approach beyond the Cerrado, improve the biomass estimation with
> remote sensing, and compare or couple it with process models like DayCent — possibly applying
> it to US cropland with SSURGO and the Cropland Data Layer.

**11. "You're a software engineer. How will you handle the soil science?"**
> I've already learned the core concepts by building this model, and I'm ready to take the soil
> science and statistics courses. My strength is turning scientific models into reliable,
> scalable software — which I think complements your lab.

**Perguntas rápidas (responda em 1 frase cada):**
- Why does clay content increase carbon retention in RothC?
- What does the soil cover factor do, and why 0.6?
- Why do tropical soils lose carbon faster than temperate ones?
- What's the difference between RMSE and bias?
- Why 0–30 cm?
- What does 3.67 mean?
- What happens to carbon in the first years after converting native vegetation to cropland?

---

## Leituras essenciais (em ordem)

1. Paustian et al. (2016) — *Climate-smart soils*, Nature.
2. Coleman & Jenkinson — manual do RothC-26.3.
3. IPCC (2019) Refinement, Vol. 4, Cap. 2 e 5.
4. Corbeels et al. (2016) — Scientific Reports 6:21450 (a base da sua calibração).
5. Smith et al. (2020) — sobre medir, reportar e verificar mudanças de carbono no solo, Global Change Biology.
6. Um artigo do DayCent / COMET-Farm (grupo da CSU) — leia antes de escrever para eles.

---

## Checklist final (antes de falar com um orientador)

- [ ] Explico o RothC desenhando os 5 compartimentos num papel.
- [ ] Explico a calibração e a validação com os números certos.
- [ ] Explico como os fatores do IPCC entram no RothC.
- [ ] Explico o histórico do MapBiomas e por que ele importa.
- [ ] Listo as 8 limitações sem consultar.
- [ ] Faço o pitch de 2 minutos em inglês sem ler.
- [ ] Li pelo menos 2 artigos do professor com quem vou falar.
