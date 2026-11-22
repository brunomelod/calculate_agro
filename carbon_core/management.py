"""
Parâmetros de cultura e de manejo para o modelo brasileiro.

Tudo que é "número de tabela" fica aqui, num lugar só, para facilitar revisão
e calibração com dados de campo (Embrapa / experimentos de longa duração).

Fontes dos valores padrão (revisar antes de publicar):
- Índice de colheita (IC) e razão raiz:parte aérea (R:S): valores típicos de
  literatura, na linha do IPCC 2019 Refinement, Vol. 4, Cap. 11 (Tab. 11.1a).
- Rizodeposição: 65% do C de raiz (Bolinder et al., 2007).
- Fatores de manejo F_MG (preparo) e F_I (insumos): IPCC 2006/2019, Vol. 4,
  Cap. 5, Tab. 5.5, clima tropical seco (< 1000 mm) e úmido (>= 1000 mm).
- Razão DPM/RPM: valores padrão do RothC-26.3.
"""
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict

FC = 0.45                 # fração de C na matéria seca
RHIZODEPOSITION = 0.65    # C extra-raiz como fração do C de raiz

TROPICAL_MOIST_MM = 1000.0


def _load_calibration() -> dict:
    """
    Parâmetros calibrados com dados de campo (carbon_core/calibration/params.json,
    gerado por `python -m carbon_core.calibration.cerrado`). Sem o arquivo,
    usa o RothC padrão (K_SCALE = 1).
    """
    path = Path(__file__).parent / "calibration" / "params.json"
    try:
        data = json.loads(path.read_text())
        return {"k_scale": float(data["k_scale"]), "source": data.get("source", ""),
                "validation_rmse_tC_ha": data.get("validation_nt", {}).get("rmse_tC_ha")}
    except Exception:
        return {"k_scale": 1.0, "source": "RothC padrão (sem calibração)", "validation_rmse_tC_ha": None}


CALIBRATION = _load_calibration()
K_SCALE = CALIBRATION["k_scale"]   # multiplicador das taxas de decomposição (calibrado no Cerrado)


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


CROPS: Dict[str, CropParams] = {
    "generic":   CropParams("Genérico",               0.45, 0.22, 1.0, 7,  1.44),
    "soybean":   CropParams("Soja",                   0.42, 0.19, 1.0, 5,  1.44),
    "corn":      CropParams("Milho",                  0.50, 0.22, 1.0, 6,  1.44),
    "soy_corn":  CropParams("Soja + milho safrinha",  0.46, 0.20, 1.0, 10, 1.44),
    "sugarcane": CropParams("Cana-de-açúcar",         0.75, 0.20, 0.8, 12, 1.44, dry_matter=0.30),
    "coffee":    CropParams("Café",                   0.10, 0.30, 1.0, 12, 0.67, tillable=False, has_yield=False),
    "cotton":    CropParams("Algodão",                0.35, 0.20, 1.0, 6,  1.44, dry_matter=0.90),
    "rice":      CropParams("Arroz",                  0.45, 0.16, 1.0, 5,  1.44),
    "beans":     CropParams("Feijão",                 0.50, 0.19, 1.0, 4,  1.44),
    "wheat":     CropParams("Trigo",                  0.40, 0.24, 1.0, 5,  1.44),
    "sorghum":   CropParams("Sorgo",                  0.35, 0.22, 1.0, 5,  1.44),
    "cassava":   CropParams("Mandioca",               0.60, 0.10, 1.0, 10, 1.44, dry_matter=0.35),
    "pasture":   CropParams("Pastagem",               0.50, 1.60, 1.0, 12, 1.44, tillable=False, has_yield=False),
}

# Sistemas com duas safras no ano: produtividade informada por safra
DOUBLE_CROP_SYSTEMS = {"soy_corn": ("soybean", "corn")}

SACK_KG = 60.0   # saca padrão


TILLAGE_OPTIONS = ("conventional", "reduced", "no_till")

# F_MG — razão de estoque em relação ao preparo convencional (tropical)
F_TILLAGE = {
    "dry":   {"conventional": 1.00, "reduced": 0.99, "no_till": 1.04},
    "moist": {"conventional": 1.00, "reduced": 1.04, "no_till": 1.10},
}

# F_I — razão de estoque em relação a insumo "médio" (tropical)
F_INPUT = {
    "dry":   {"medium": 1.00, "high": 1.04, "high_manure": 1.37},
    "moist": {"medium": 1.00, "high": 1.11, "high_manure": 1.44},
}


@dataclass(frozen=True)
class Management:
    tillage: str = "conventional"
    cover_crop: bool = False
    organic_amendment: bool = False

    def normalized(self, crop: CropParams) -> "Management":
        tillage = self.tillage if self.tillage in TILLAGE_OPTIONS else "conventional"
        if not crop.tillable:
            tillage = "no_till"  # perenes/pastagem: solo não é revolvido anualmente
        return Management(tillage, bool(self.cover_crop), bool(self.organic_amendment))

    def to_dict(self) -> dict:
        return asdict(self)


def get_crop(crop_type: str) -> CropParams:
    return CROPS.get((crop_type or "generic").strip().lower(), CROPS["generic"])


def climate_zone(annual_precip_mm: float) -> str:
    return "moist" if annual_precip_mm >= TROPICAL_MOIST_MM else "dry"


def management_factors(mgmt: Management, crop: CropParams, annual_precip_mm: float) -> dict:
    """
    Converte o manejo em parâmetros do RothC.

    As taxas incluem K_SCALE, calibrado com dados de campo do Cerrado.

    O RothC tem estoque de equilíbrio (fração ativa) inversamente proporcional
    à taxa de decomposição e diretamente proporcional à entrada de C. Assim:
      - preparo:  multiplicador de taxa = 1 / F_MG
      - insumos:  multiplicador de entrada = F_I
    o que faz o equilíbrio do modelo reproduzir as razões do IPCC, enquanto o
    RothC fornece a dinâmica no tempo e o nível absoluto.
    """
    mgmt = mgmt.normalized(crop)
    zone = climate_zone(annual_precip_mm)

    if mgmt.organic_amendment:
        input_level = "high_manure"
    elif mgmt.cover_crop:
        input_level = "high"
    else:
        input_level = "medium"

    f_mg = F_TILLAGE[zone][mgmt.tillage]
    f_i = F_INPUT[zone][input_level]
    months_covered = 12 if mgmt.cover_crop else crop.months_covered

    return {
        "management": mgmt,
        "climate_zone": zone,
        "input_level": input_level,
        "f_mg": f_mg,
        "f_i": f_i,
        "rate_factor": K_SCALE / f_mg,
        "input_factor": f_i,
        "months_covered": months_covered,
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
