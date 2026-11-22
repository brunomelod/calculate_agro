from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

NO_CACHE = {"Cache-Control": "no-cache"}   # páginas sempre revalidadas (scripts têm ?v=)
from pydantic import BaseModel, Field, model_validator
from typing import List, Optional, Literal
import logging
import os
import sys
from datetime import date
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

web_dir = project_root / "web"
static_dir = web_dir / "static"

from carbon_core.carbon_balance import calculate_annual_carbon_balance_from_location
from carbon_core.management import Management, TILLAGE_OPTIONS, yield_to_tonnes
from carbon_core.config import SENTINEL_HUB_CLIENT_ID, SENTINEL_HUB_CLIENT_SECRET
from api.utils import calculate_polygon_area, get_polygon_center, validate_area_limit, generate_tile_centers

logger = logging.getLogger("carbon_api")

app = FastAPI(title="Carbon Balance API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",")],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


class Coordinate(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)


Tillage = Literal["conventional", "reduced", "no_till"]


class ManagementIn(BaseModel):
    tillage: Tillage = "conventional"
    cover_crop: bool = False
    organic_amendment: bool = False
    pasture_condition: Literal["nominal", "high_intensity", "severely_degraded", "improved"] = "nominal"

    def to_core(self) -> Management:
        return Management(self.tillage, self.cover_crop, self.organic_amendment, self.pasture_condition)


class SoilLabIn(BaseModel):
    """Dados do laudo de análise de solo."""
    value: float = Field(..., gt=0, le=1000, description="Teor de MO ou C, na unidade indicada")
    unit: Literal["mo_pct", "mo_g_dm3", "c_pct", "c_g_kg"] = "mo_pct"
    depth_cm: float = Field(20.0, ge=5, le=100, description="Profundidade da amostra (cm)")
    bulk_density: Optional[float] = Field(None, ge=0.5, le=2.0, description="Densidade do solo (g/cm³)")

    @model_validator(mode="after")
    def plausible(self):
        limits = {"mo_pct": 25, "c_pct": 15, "c_g_kg": 150, "mo_g_dm3": 250}
        if self.value > limits[self.unit]:
            raise ValueError(f"Valor de {self.value} fora do esperado para a unidade {self.unit}")
        return self


class AreaRequest(BaseModel):
    coordinates: List[Coordinate] = Field(..., min_length=3)
    start_date: date
    end_date: date
    crop_type: str = "generic"
    analysis_mode: Literal["center", "tiles"] = "center"
    max_tiles: int = Field(25, ge=1, le=49)
    clay_fraction: Optional[float] = Field(None, ge=0, le=1)
    temperature: Optional[float] = Field(None, ge=-30, le=50)
    precipitation: Optional[float] = Field(None, ge=0, le=10000)
    soc_stock: Optional[float] = Field(None, gt=0, le=500, description="Estoque de C 0-30 cm medido (tC/ha)")
    management: ManagementIn = ManagementIn()
    scenario: Optional[ManagementIn] = None
    scenario_years: int = Field(20, ge=1, le=100)
    yield_main: Optional[float] = Field(None, gt=0, le=300, description="Produtividade (safra principal)")
    yield_second: Optional[float] = Field(None, gt=0, le=300, description="Produtividade da 2ª safra (safrinha)")
    yield_unit: Literal["sc_ha", "t_ha"] = "sc_ha"
    soil_lab: Optional[SoilLabIn] = None

    @model_validator(mode="after")
    def check_dates(self):
        if self.start_date >= self.end_date:
            raise ValueError("A data inicial deve ser anterior à data final")
        if self.end_date > date.today():
            raise ValueError("A data final não pode estar no futuro")
        return self


def _model_kwargs(request: "AreaRequest") -> dict:
    return dict(
        start_date=request.start_date.isoformat(),
        end_date=request.end_date.isoformat(),
        client_id=SENTINEL_HUB_CLIENT_ID,
        client_secret=SENTINEL_HUB_CLIENT_SECRET,
        crop_type=request.crop_type,
        clay_fraction=request.clay_fraction,
        temperature=request.temperature,
        precipitation=request.precipitation,
        soc_stock=request.soc_stock,
        management=request.management.to_core(),
        scenario=request.scenario.to_core() if request.scenario else None,
        years=request.scenario_years,
        yield_main_t=yield_to_tonnes(request.yield_main, request.yield_unit) if request.yield_main else None,
        yield_second_t=yield_to_tonnes(request.yield_second, request.yield_unit) if request.yield_second else None,
        soil_lab=request.soil_lab.model_dump() if request.soil_lab else None,
    )


SUMMARY_KEYS = (
    "biomass_t_ha", "carbon_input_tC_ha", "carbon_loss_tC_ha",
    "delta_soc_tC_ha", "co2e_t_ha", "soc_stock_initial_tC_ha",
)


@app.get("/")
async def site():
    """Site institucional."""
    return FileResponse(str(web_dir / "site.html"), headers=NO_CACHE)


@app.get("/app")
async def platform():
    """Plataforma (mapa + cálculo)."""
    return FileResponse(str(web_dir / "index.html"), headers=NO_CACHE)


@app.post("/api/calculate")
def calculate_carbon_balance(request: AreaRequest):
    if len(request.coordinates) < 3:
        raise HTTPException(status_code=400, detail="Mínimo de 3 coordenadas necessário")
    
    coords = [(c.lat, c.lon) for c in request.coordinates]
    
    area_hectares = calculate_polygon_area(coords)
    
    if area_hectares <= 0:
        raise HTTPException(status_code=400, detail="Área inválida")

    # Guardrails: este app calcula NDVI em um buffer quadrado ao redor do centro e
    # clima/solo em um único ponto (centroide). Para áreas muito grandes isso pode
    # ficar pouco representativo e/ou pesado para processamento.
    HARD_MAX_AREA_HA = 50000.0
    if area_hectares > HARD_MAX_AREA_HA:
        raise HTTPException(
            status_code=400,
            detail=f"Área muito grande ({area_hectares:.3f} ha). Reduza a área (máx {HARD_MAX_AREA_HA:.0f} ha) para processamento."
        )
    
    center_lat, center_lon = get_polygon_center(coords)
    
    buffer_size = validate_area_limit(area_hectares)
    
    if not SENTINEL_HUB_CLIENT_ID or not SENTINEL_HUB_CLIENT_SECRET:
        raise HTTPException(
            status_code=500,
            detail="Credenciais do Sentinel Hub não configuradas. Configure no arquivo .env"
        )
    
    try:
        base_meta = {
            "area_hectares": round(area_hectares, 4),
            "center": {"lat": center_lat, "lon": center_lon},
            "analysis_mode": request.analysis_mode,
        }

        if request.analysis_mode == "tiles":
            tile_plan = generate_tile_centers(
                polygon=coords,
                target_tiles=request.max_tiles,
                max_tiles=request.max_tiles
            )
            centers = tile_plan["centers"]
            dlat = tile_plan["tile_size_degrees"]["dlat"]
            dlon = tile_plan["tile_size_degrees"]["dlon"]
            tile_buffer_deg = max(dlat, dlon, 0.005)

            tiles = []
            ok = 0
            errors = 0

            sums = {k: 0.0 for k in SUMMARY_KEYS}
            ok_results = []

            for c in centers:
                tile_id = c["id"]
                lat = c["lat"]
                lon = c["lon"]

                tile_bbox = {
                    "min_lat": lat - dlat / 2.0,
                    "min_lon": lon - dlon / 2.0,
                    "max_lat": lat + dlat / 2.0,
                    "max_lon": lon + dlon / 2.0,
                }

                try:
                    r = calculate_annual_carbon_balance_from_location(
                        latitude=lat,
                        longitude=lon,
                        buffer_size=tile_buffer_deg,
                        n_simulations=500,
                        **_model_kwargs(request),
                    )
                    ok += 1
                    ok_results.append(r)
                    for k in sums:
                        sums[k] += float(r.get(k, 0.0))

                    tiles.append({
                        "id": tile_id,
                        "center": {"lat": lat, "lon": lon},
                        "bbox": tile_bbox,
                        "status": "ok",
                        "result": r,
                    })
                except Exception as e:
                    errors += 1
                    tiles.append({
                        "id": tile_id,
                        "center": {"lat": lat, "lon": lon},
                        "bbox": tile_bbox,
                        "status": "error",
                        "error": str(e),
                    })

            summary = {}
            if ok > 0:
                for k, v in sums.items():
                    summary[k] = round(v / ok, 3)
                # trajetórias e cenário: média dos tiles válidos
                first = ok_results[0]
                traj = {"years": first["trajectory"]["years"]}
                for key in ("baseline_tC_ha", "scenario_tC_ha"):
                    if key in first["trajectory"]:
                        traj[key] = [round(sum(t["trajectory"][key][i] for t in ok_results) / ok, 2)
                                     for i in range(len(traj["years"]))]
                summary["trajectory"] = traj
                summary["management_used"] = first["management_used"]
                for key in ("region", "land_use", "soc_history", "calibration", "model"):
                    if first.get(key) is not None:
                        summary[key] = first[key]
                if "scenario" in first:
                    scen = dict(first["scenario"])
                    for k in ("additional_tC_ha", "additional_tCO2e_ha", "additional_tCO2e_ha_yr"):
                        scen[k] = round(sum(t["scenario"][k] for t in ok_results) / ok, 3)
                    summary["scenario"] = scen
                tile_warnings = {w for t in ok_results for w in t.get("warnings", []) 
                                 if any(k in w for k in ("SoilGrids", "TerraClimate", "MapBiomas", "Bioma", "calibração"))}

            warnings = sorted(tile_warnings) if ok > 0 else []
            if area_hectares > 1000:
                warnings.append(
                    "Modo Tiles ativo: resultados são estimados por amostragem (grid) dentro do polígono e agregados por média. "
                    "Isso é mais representativo que o centroide, mas ainda é uma aproximação."
                )
            if errors > 0:
                warnings.append(
                    f"{errors} tile(s) falharam (ex.: nuvem/no-data). A média foi calculada com {ok} tile(s) válidos."
                )

            return {
                **base_meta,
                "buffer_size_degrees_used": tile_buffer_deg,
                "tile_plan": tile_plan,
                "tile_stats": {"ok": ok, "errors": errors, "total": len(tiles)},
                "summary": summary,
                "tiles": tiles,
                **({"warnings": warnings} if warnings else {}),
            }

        # modo center (padrão)
        result = calculate_annual_carbon_balance_from_location(
            latitude=center_lat,
            longitude=center_lon,
            buffer_size=buffer_size,
            **_model_kwargs(request),
        )

        result["area_hectares"] = base_meta["area_hectares"]
        result["center"] = base_meta["center"]
        result["analysis_mode"] = "center"
        result["buffer_size_degrees_used"] = buffer_size

        warnings = list(result.get("warnings", []))
        if area_hectares > 1000:
            warnings.append(
                "Área grande: clima/solo são amostrados apenas no centroide e o NDVI é calculado em um buffer quadrado ao redor do centro. "
                "Para melhor representatividade, use 'Tiles' ou divida a área em talhões menores."
            )
        if warnings:
            result["warnings"] = warnings

        return result
    
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Falha no cálculo")
        raise HTTPException(status_code=502, detail=f"Falha ao obter dados ou calcular: {str(e).splitlines()[0][:300]}")


@app.get("/api/health")
async def health():
    return {"status": "ok"}

