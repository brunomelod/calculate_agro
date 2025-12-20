from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import List, Optional
import sys
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

web_dir = project_root / "web"
static_dir = web_dir / "static"

from carbon_core.carbon_balance import calculate_annual_carbon_balance_from_location
from carbon_core.config import SENTINEL_HUB_CLIENT_ID, SENTINEL_HUB_CLIENT_SECRET
from api.utils import calculate_polygon_area, get_polygon_center, validate_area_limit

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
    
    center_lat, center_lon = get_polygon_center(coords)
    
    buffer_size = validate_area_limit(area_hectares)
    
    if not SENTINEL_HUB_CLIENT_ID or not SENTINEL_HUB_CLIENT_SECRET:
        raise HTTPException(
            status_code=500,
            detail="Credenciais do Sentinel Hub não configuradas. Configure no arquivo .env"
        )
    
    try:
        result = calculate_annual_carbon_balance_from_location(
            latitude=center_lat,
            longitude=center_lon,
            start_date=request.start_date,
            end_date=request.end_date,
            client_id=SENTINEL_HUB_CLIENT_ID,
            client_secret=SENTINEL_HUB_CLIENT_SECRET,
            clay_fraction=request.clay_fraction,
            temperature=request.temperature,
            precipitation=request.precipitation,
            buffer_size=buffer_size
        )
        
        result["area_hectares"] = round(area_hectares, 4)
        result["center"] = {"lat": center_lat, "lon": center_lon}
        
        return result
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/health")
async def health():
    return {"status": "ok"}

