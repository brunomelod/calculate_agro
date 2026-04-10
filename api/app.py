from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import List, Optional, Literal
import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

web_dir = project_root / "web"
static_dir = web_dir / "static"

from carbon_core.carbon_balance import calculate_annual_carbon_balance_from_location
from carbon_core.config import SENTINEL_HUB_CLIENT_ID, SENTINEL_HUB_CLIENT_SECRET
from api.utils import calculate_polygon_area, get_polygon_center, validate_area_limit, generate_tile_centers

app = FastAPI(title="Carbon Balance API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


class Coordinate(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)


class AreaRequest(BaseModel):
    coordinates: List[Coordinate] = Field(..., min_items=3)
    start_date: str
    end_date: str
    crop_type: str = "generic"
    analysis_mode: Literal["center", "tiles"] = "center"
    max_tiles: int = Field(25, ge=1, le=49)
    clay_fraction: Optional[float] = Field(None, ge=0, le=1)
    temperature: Optional[float] = None
    precipitation: Optional[float] = None


@app.get("/")
async def root():
    index_path = web_dir / "index.html"
    return FileResponse(str(index_path))


@app.post("/api/calculate")
async def calculate_carbon_balance(request: AreaRequest):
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

            sums = {
                "biomass_t_ha": 0.0,
                "carbon_input_tC_ha": 0.0,
                "stabilized_carbon_tC_ha": 0.0,
                "carbon_loss_tC_ha": 0.0,
                "delta_soc_tC_ha": 0.0,
                "co2e_t_ha": 0.0,
            }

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
                        start_date=request.start_date,
                        end_date=request.end_date,
                        client_id=SENTINEL_HUB_CLIENT_ID,
                        client_secret=SENTINEL_HUB_CLIENT_SECRET,
                        crop_type=request.crop_type,
                        clay_fraction=request.clay_fraction,
                        temperature=request.temperature,
                        precipitation=request.precipitation,
                        buffer_size=tile_buffer_deg
                    )
                    ok += 1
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

            warnings = []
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
            start_date=request.start_date,
            end_date=request.end_date,
            client_id=SENTINEL_HUB_CLIENT_ID,
            client_secret=SENTINEL_HUB_CLIENT_SECRET,
            crop_type=request.crop_type,
            clay_fraction=request.clay_fraction,
            temperature=request.temperature,
            precipitation=request.precipitation,
            buffer_size=buffer_size
        )

        result["area_hectares"] = base_meta["area_hectares"]
        result["center"] = base_meta["center"]
        result["analysis_mode"] = "center"
        result["buffer_size_degrees_used"] = buffer_size

        warnings = []
        if area_hectares > 1000:
            warnings.append(
                "Área grande: clima/solo são amostrados apenas no centroide e o NDVI é calculado em um buffer quadrado ao redor do centro. "
                "Para melhor representatividade, use 'Tiles' ou divida a área em talhões menores."
            )
        if warnings:
            result["warnings"] = warnings

        return result
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/health")
async def health():
    return {"status": "ok"}

