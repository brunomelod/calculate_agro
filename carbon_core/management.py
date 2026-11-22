"""
Parâmetros de cultura e de manejo para o modelo brasileiro.

Tudo que é "número de tabela" fica aqui, num lugar só, para facilitar revisão
e calibração com dados de campo (Embrapa / experimentos de longa duração).

Fontes dos valores padrão (revisar antes de publicar):
- Índice de colheita (IC) e razão raiz:parte aérea (R:S): valores típicos de
  literatura, na linha do IPCC 2019 Refinement, Vol. 4, Cap. 11 (Tab. 11.1a).
- Rizodeposição: 65% do C de raiz (Bolinder et al., 2007).
- Fatores de manejo F_MG (preparo) e F_I (insumos): IPCC 2019 Refinement,
  Vol. 4, Cap. 5, Tab. 5.5 (atualizada), por regime climático: tropical seco
  (< 1000 mm) e úmido, temperado quente (Sul do Brasil) seco e úmido, e
  tropical de altitude (> 1000 m) para insumos.
- Pastagem: IPCC 2019, Vol. 4, Cap. 6, Tab. 6.2 (F_MG de pastagem).
- Arroz irrigado: RothC com decomposição reduzida nos meses alagados
  (fator 0,2; Shirato & Yokozawa, 2005); IPCC não aplica preparo/insumo a arroz
  inundado.
- Razão DPM/RPM: valores padrão do RothC-26.3.
"""
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, Optional, Tuple

FC = 0.45                 # fração de C na matéria seca
RHIZODEPOSITION = 0.65    # C extra-raiz como fração do C de raiz

TROPICAL_MOIST_MM = 1000.0


BIOMES = {
    "cerrado": "Cerrado", "amazonia": "Amazônia", "mata_atlantica": "Mata Atlântica",
    "caatinga": "Caatinga", "pampa": "Pampa", "pantanal": "Pantanal",
}


def _load_calibration() -> dict:
    """
    Parâmetros calibrados com dados de campo (carbon_core/calibration/params.json,
    gerado por `python -m carbon_core.calibration.cerrado` e
    `python -m carbon_core.calibration.biomes`). Sem o arquivo, usa o RothC
    padrão (K_SCALE = 1).
    """
    path = Path(__file__).parent / "calibration" / "params.json"
    try:
        data = json.loads(path.read_text())
        return {"k_scale": float(data["k_scale"]), "source": data.get("source", ""),
                "validation_rmse_tC_ha": data.get("validation_nt", {}).get("rmse_tC_ha"),
                "biomes": data.get("biomes", {})}
    except Exception:
        return {"k_scale": 1.0, "source": "RothC padrão (sem calibração)", "validation_rmse_tC_ha": None,
                "biomes": {}}


CALIBRATION = _load_calibration()
K_SCALE = CALIBRATION["k_scale"]   # multiplicador das taxas de decomposição (calibrado no Cerrado)


def biome_calibration(biome: Optional[str]) -> dict:
    """
    Calibração usada para o bioma. Biomas sem calibração própria usam a do
    Cerrado (as taxas do RothC já respondem ao clima local), marcados como
    "proxy" — a incerteza de decomposição é ampliada no Monte Carlo.
    """
    own = CALIBRATION["biomes"].get(biome or "")
    if own and own.get("k_scale"):
        return {"biome": biome, "biome_label": BIOMES.get(biome, biome), "k_scale": float(own["k_scale"]),
                "status": "calibrated", "source": own.get("source", ""),
                "validation_rmse_tC_ha": own.get("validation_rmse_tC_ha")}
    return {"biome": biome, "biome_label": BIOMES.get(biome, biome or "não identificado"), "k_scale": K_SCALE,
            "status": "proxy" if biome else "unknown",
            "source": "Calibração do Cerrado aplicada (sem experimentos de longa duração calibrados para este bioma)",
            "validation_rmse_tC_ha": None}


@dataclass(frozen=True)
class CropParams:
    label: str
    harvest_index: float      # fração da parte aérea removida (colheita / pastejo)
    root_shoot: float         # razão raiz:parte aérea
    residue_retention: float  # fração do resíduo que fica no campo
    months_covered: int       # meses com cobertura vegetal (fator c do RothC)
    dpm_rpm: float            # qualidade do resíduo (RothC)
    tillable: bool = True     # se faz sentido falar em preparo do solo
    dry_matter: float = 0.87  # fração de matéria seca do produto colhido (grãos ~13% umidade)
    has_yield: bool = True    # se faz sentido informar produtividade
    paddy: bool = False       # arroz inundado: meses alagados, sem fatores de preparo/insumo
    grassland: bool = False   # pastagem: usa fatores de manejo de pastagem (IPCC Cap. 6)


CROPS: Dict[str, CropParams] = {
    "generic":   CropParams("Genérico",               0.45, 0.22, 1.0, 7,  1.44),
    "soybean":   CropParams("Soja",                   0.42, 0.19, 1.0, 5,  1.44),
    "corn":      CropParams("Milho",                  0.50, 0.22, 1.0, 6,  1.44),
    "soy_corn":  CropParams("Soja + milho safrinha",  0.46, 0.20, 1.0, 10, 1.44),
    "soy_wheat": CropParams("Soja + trigo",           0.42, 0.21, 1.0, 10, 1.44),
    "sugarcane": CropParams("Cana-de-açúcar",         0.75, 0.20, 0.8, 12, 1.44, dry_matter=0.30),
    "coffee":    CropParams("Café",                   0.10, 0.30, 1.0, 12, 0.67, tillable=False, has_yield=False),
    "cotton":    CropParams("Algodão",                0.35, 0.20, 1.0, 6,  1.44, dry_matter=0.90),
    "rice":      CropParams("Arroz de sequeiro",      0.45, 0.16, 1.0, 5,  1.44),
    "rice_irrigated": CropParams("Arroz irrigado",    0.45, 0.16, 1.0, 5,  1.44, tillable=False, paddy=True),
    "beans":     CropParams("Feijão",                 0.50, 0.19, 1.0, 4,  1.44),
    "wheat":     CropParams("Trigo",                  0.40, 0.24, 1.0, 5,  1.44),
    "sorghum":   CropParams("Sorgo",                  0.35, 0.22, 1.0, 5,  1.44),
    "cassava":   CropParams("Mandioca",               0.60, 0.10, 1.0, 10, 1.44, dry_matter=0.35),
    "pasture":   CropParams("Pastagem",               0.50, 1.60, 1.0, 12, 1.44, tillable=False, has_yield=False,
                            grassland=True),
    # ILPF: lavoura (soja) + braquiária pastejada no mesmo ano; IC combina grão e pastejo
    "ilpf":      CropParams("Integração lavoura-pecuária (ILP/ILPF)", 0.35, 0.60, 1.0, 12, 1.0, has_yield=False),
    # Eucalipto: biomassa anual = produção aérea; IC = fração da produção exportada como madeira;
    # galhos, folhas e casca ficam no campo; resíduo lenhoso (DPM/RPM de floresta)
    "eucalyptus": CropParams("Eucalipto",             0.65, 0.15, 1.0, 12, 0.25, tillable=False, has_yield=False),
}

# Sistemas com duas safras no ano: produtividade informada por safra
DOUBLE_CROP_SYSTEMS = {"soy_corn": ("soybean", "corn"), "soy_wheat": ("soybean", "wheat")}

# Arroz irrigado no Brasil (safra de verão): lâmina d'água de ~nov a fev
PADDY_FLOODED_MONTHS = (0, 1, 10, 11)   # jan, fev, nov, dez (índices 0-11)

SACK_KG = 60.0   # saca padrão


TILLAGE_OPTIONS = ("conventional", "reduced", "no_till")

# F_MG — razão de estoque em relação ao preparo convencional (IPCC 2019, Tab. 5.5)
F_TILLAGE_BY_REGIME = {
    ("tropical", "dry"):         {"conventional": 1.00, "reduced": 0.99, "no_till": 1.04},
    ("tropical", "moist"):       {"conventional": 1.00, "reduced": 1.04, "no_till": 1.10},
    ("warm_temperate", "dry"):   {"conventional": 1.00, "reduced": 0.99, "no_till": 1.04},
    ("warm_temperate", "moist"): {"conventional": 1.00, "reduced": 1.05, "no_till": 1.10},
}
# A tabela não traz preparo para tropical de altitude: usa-se a tropical do mesmo regime de umidade.

# F_I — razão de estoque em relação a insumo "médio" (IPCC 2019, Tab. 5.5)
F_INPUT_BY_REGIME = {
    "dry":     {"medium": 1.00, "high": 1.04, "high_manure": 1.37},
    "moist":   {"medium": 1.00, "high": 1.11, "high_manure": 1.44},
    "montane": {"medium": 1.00, "high": 1.08, "high_manure": 1.41},
}

# Compatibilidade (calibração do Cerrado): tabelas tropicais
F_TILLAGE = {"dry": F_TILLAGE_BY_REGIME[("tropical", "dry")], "moist": F_TILLAGE_BY_REGIME[("tropical", "moist")]}
F_INPUT = {"dry": F_INPUT_BY_REGIME["dry"], "moist": F_INPUT_BY_REGIME["moist"]}

# F_MG de pastagem (IPCC 2019, Vol. 4, Cap. 6, Tab. 6.2)
PASTURE_OPTIONS = ("nominal", "high_intensity", "severely_degraded", "improved")
PASTURE_LABELS = {"nominal": "Manejo nominal (não degradada)", "high_intensity": "Pastejo intenso / degradação moderada",
                  "severely_degraded": "Severamente degradada", "improved": "Melhorada (adubação, lotação ajustada)"}
F_PASTURE = {"nominal": 1.00, "high_intensity": 0.90, "severely_degraded": 0.70}
F_PASTURE_IMPROVED = {"tropical": 1.17, "warm_temperate": 1.14, "tropical_montane": 1.16}

TEMP_REGIMES = {"tropical": "Tropical", "warm_temperate": "Temperado quente (subtropical)",
                "tropical_montane": "Tropical de altitude"}


@dataclass(frozen=True)
class Management:
    tillage: str = "conventional"
    cover_crop: bool = False
    organic_amendment: bool = False
    pasture_condition: str = "nominal"   # só para pastagem

    def normalized(self, crop: CropParams) -> "Management":
        tillage = self.tillage if self.tillage in TILLAGE_OPTIONS else "conventional"
        if not crop.tillable:
            tillage = "no_till"  # perenes/pastagem: solo não é revolvido anualmente
        pasture = self.pasture_condition if self.pasture_condition in PASTURE_OPTIONS else "nominal"
        if not crop.grassland:
            pasture = "nominal"
        return Management(tillage, bool(self.cover_crop), bool(self.organic_amendment), pasture)

    def to_dict(self) -> dict:
        return asdict(self)


def get_crop(crop_type: str) -> CropParams:
    return CROPS.get((crop_type or "generic").strip().lower(), CROPS["generic"])


def climate_zone(annual_precip_mm: float) -> str:
    return "moist" if annual_precip_mm >= TROPICAL_MOIST_MM else "dry"


def climate_regime(annual_precip_mm: float, mean_temp_c: Optional[float] = None,
                   annual_pet_mm: Optional[float] = None, elevation_m: Optional[float] = None) -> Tuple[str, str]:
    """
    Regime climático do IPCC (Vol. 4, Cap. 3):
      - temperatura: tropical (média anual >= 18 °C), temperado quente (< 18 °C);
        tropical acima de 1000 m = tropical de altitude
      - umidade: tropical úmido se chuva >= 1000 mm; temperado úmido se chuva > PET
    Sem temperatura, assume tropical (comportamento anterior).
    """
    if mean_temp_c is not None and mean_temp_c < 18.0:
        moist = (annual_precip_mm > annual_pet_mm) if annual_pet_mm else annual_precip_mm >= TROPICAL_MOIST_MM
        return "warm_temperate", "moist" if moist else "dry"
    temp_regime = "tropical_montane" if (elevation_m is not None and elevation_m > 1000) else "tropical"
    return temp_regime, climate_zone(annual_precip_mm)


def management_factors(mgmt: Management, crop: CropParams, annual_precip_mm: float, *,
                       mean_temp_c: Optional[float] = None, annual_pet_mm: Optional[float] = None,
                       elevation_m: Optional[float] = None, biome: Optional[str] = None) -> dict:
    """
    Converte o manejo em parâmetros do RothC.

    As taxas incluem K_SCALE do bioma (calibrado com dados de campo do Cerrado;
    demais biomas usam a do Cerrado até terem calibração própria).

    O RothC tem estoque de equilíbrio (fração ativa) inversamente proporcional
    à taxa de decomposição e diretamente proporcional à entrada de C. Assim:
      - preparo:  multiplicador de taxa = 1 / F_MG
      - insumos:  multiplicador de entrada = F_I
    o que faz o equilíbrio do modelo reproduzir as razões do IPCC, enquanto o
    RothC fornece a dinâmica no tempo e o nível absoluto.
    """
    mgmt = mgmt.normalized(crop)
    temp_regime, zone = climate_regime(annual_precip_mm, mean_temp_c, annual_pet_mm, elevation_m)
    cal = biome_calibration(biome)

    if mgmt.organic_amendment:
        input_level = "high_manure"
    elif mgmt.cover_crop:
        input_level = "high"
    else:
        input_level = "medium"

    till_table = F_TILLAGE_BY_REGIME[("warm_temperate" if temp_regime == "warm_temperate" else "tropical", zone)]
    input_table = F_INPUT_BY_REGIME["montane" if temp_regime == "tropical_montane" else zone]

    if crop.paddy:
        # IPCC: para arroz inundado, fatores de preparo e de insumo não se aplicam
        f_mg, f_i, input_level = 1.0, 1.0, "medium"
    elif crop.grassland:
        f_mg = (F_PASTURE_IMPROVED[temp_regime] if mgmt.pasture_condition == "improved"
                else F_PASTURE[mgmt.pasture_condition])
        f_i = input_table[input_level]
    else:
        f_mg = till_table[mgmt.tillage]
        f_i = input_table[input_level]
    months_covered = 12 if mgmt.cover_crop else crop.months_covered
    flooded = None
    if crop.paddy:
        flooded = [m in PADDY_FLOODED_MONTHS for m in range(12)]

    return {
        "management": mgmt,
        "climate_zone": zone,
        "temperature_regime": temp_regime,
        "input_level": input_level,
        "f_mg": f_mg,
        "f_i": f_i,
        "rate_factor": cal["k_scale"] / f_mg,
        "input_factor": f_i,
        "months_covered": months_covered,
        "flooded": flooded,
        "calibration": cal,
    }


def carbon_inputs(aboveground_biomass_t_ha: float, crop: CropParams) -> dict:
    """
    Entrada anual de C ao solo a partir da biomassa aérea (t MS/ha):
      resíduo aéreo = AGB * (1 - IC) * retenção * FC
      raiz          = AGB * R:S * FC
      rizodeposição = raiz * 0.65
    """
    agb = max(0.0, float(aboveground_biomass_t_ha))
    residue = agb * (1.0 - crop.harvest_index) * crop.residue_retention * FC
    root = agb * crop.root_shoot * FC
    rhizo = root * RHIZODEPOSITION
    return {
        "residue_tC_ha": residue,
        "root_tC_ha": root,
        "rhizodeposition_tC_ha": rhizo,
        "total_tC_ha": residue + root + rhizo,
    }


def yield_to_tonnes(value: float, unit: str) -> float:
    """Converte produtividade para t/ha (produto como colhido)."""
    v = max(0.0, float(value))
    return v * SACK_KG / 1000.0 if unit == "sc_ha" else v


def biomass_from_yield(crop_type: str, yield_main_t: float, yield_second_t: float = None) -> dict:
    """
    Biomassa aérea (t MS/ha) e entradas de C a partir da produtividade colhida:
      MS colhida = produtividade * fração de matéria seca
      biomassa aérea = MS colhida / índice de colheita
    Para soja + milho safrinha, cada safra é calculada com os parâmetros da
    sua cultura e as entradas são somadas.
    """
    key = (crop_type or "generic").strip().lower()
    parts = []
    if key in DOUBLE_CROP_SYSTEMS:
        first, second = DOUBLE_CROP_SYSTEMS[key]
        parts.append((CROPS[first], yield_main_t))
        if yield_second_t:
            parts.append((CROPS[second], yield_second_t))
    else:
        parts.append((get_crop(key), yield_main_t))

    biomass = 0.0
    totals = {"residue_tC_ha": 0.0, "root_tC_ha": 0.0, "rhizodeposition_tC_ha": 0.0, "total_tC_ha": 0.0}
    for crop, y in parts:
        if not y:
            continue
        agb = y * crop.dry_matter / crop.harvest_index
        biomass += agb
        for k, v in carbon_inputs(agb, crop).items():
            totals[k] += v
    return {"biomass_t_ha": biomass, "inputs": totals}
