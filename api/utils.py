import math
from typing import List, Tuple, Dict


def calculate_polygon_area(coordinates: List[Tuple[float, float]]) -> float:

    if len(coordinates) < 3:
        return 0.0
    
    R = 6371000
    area_sqm = 0.0
    n = len(coordinates)
    
    for i in range(n):
        j = (i + 1) % n
        lat1_rad = math.radians(coordinates[i][0])
        lon1_rad = math.radians(coordinates[i][1])
        lat2_rad = math.radians(coordinates[j][0])
        lon2_rad = math.radians(coordinates[j][1])
        
        area_sqm += (lon2_rad - lon1_rad) * (
            2 + math.sin(lat1_rad) + math.sin(lat2_rad)
        )
    
    area_sqm = abs(area_sqm) * R * R / 2.0
    
    area_hectares = area_sqm / 10000.0
    return area_hectares


def get_polygon_center(coordinates: List[Tuple[float, float]]) -> Tuple[float, float]:
    """
    Calcula o centroide (centro) de um polígono.
    """
    if not coordinates:
        return (0.0, 0.0)
    
    total_lat = sum(c[0] for c in coordinates)
    total_lon = sum(c[1] for c in coordinates)
    
    center_lat = total_lat / len(coordinates)
    center_lon = total_lon / len(coordinates)
    
    return (center_lat, center_lon)


def validate_area_limit(area_hectares: float) -> float:
    """
    Calcula buffer_size apropriado baseado na área.
    Retorna o buffer_size em graus.
    """
    side_meters = math.sqrt(area_hectares * 10000)
    buffer_size_degrees = (side_meters / 111320) * 1.2
    
    return max(buffer_size_degrees, 0.005)


def get_polygon_bbox(coordinates: List[Tuple[float, float]]) -> Tuple[float, float, float, float]:
    """
    Retorna bounding box do polígono (min_lat, min_lon, max_lat, max_lon).
    """
    lats = [c[0] for c in coordinates]
    lons = [c[1] for c in coordinates]
    return (min(lats), min(lons), max(lats), max(lons))


def point_in_polygon(lat: float, lon: float, polygon: List[Tuple[float, float]]) -> bool:
    """
    Ray casting para verificar se ponto (lat, lon) está dentro do polígono.
    Polígono em lista de (lat, lon).
    """
    inside = False
    n = len(polygon)
    if n < 3:
        return False

    for i in range(n):
        j = (i - 1) % n
        yi, xi = polygon[i][0], polygon[i][1]
        yj, xj = polygon[j][0], polygon[j][1]

        intersect = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
        )
        if intersect:
            inside = not inside
    return inside


def generate_tile_centers(
    polygon: List[Tuple[float, float]],
    target_tiles: int = 25,
    max_tiles: int = 49
) -> Dict:
    """
    Gera centros de tiles dentro do polígono, tentando manter o total <= max_tiles.
    Retorna:
      - centers: lista de {id, lat, lon}
      - tile_size_m: lado aproximado do tile em metros
      - tile_size_degrees: (dlat, dlon)
    """
    max_tiles = max(1, int(max_tiles))
    target_tiles = max(1, int(target_tiles))

    area_ha = calculate_polygon_area(polygon)
    area_m2 = max(area_ha * 10000.0, 1.0)

    min_lat, min_lon, max_lat, max_lon = get_polygon_bbox(polygon)
    mean_lat = (min_lat + max_lat) / 2.0
    cos_lat = max(0.2, abs(math.cos(math.radians(mean_lat))))

    # comece com um tamanho que produz ~target_tiles
    tile_side_m = math.sqrt(area_m2 / float(target_tiles))

    def _make(tile_m: float):
        dlat = tile_m / 111320.0
        dlon = tile_m / (111320.0 * cos_lat)

        lat0 = min_lat + dlat / 2.0
        lon0 = min_lon + dlon / 2.0

        centers = []
        tid = 0
        lat = lat0
        while lat <= max_lat - dlat / 2.0 + 1e-12:
            lon = lon0
            while lon <= max_lon - dlon / 2.0 + 1e-12:
                if point_in_polygon(lat, lon, polygon):
                    centers.append({"id": tid, "lat": lat, "lon": lon})
                    tid += 1
                lon += dlon
            lat += dlat
        return centers, dlat, dlon

    centers, dlat, dlon = _make(tile_side_m)

    # ajuste para limitar max_tiles (poucas iterações)
    for _ in range(4):
        if len(centers) <= max_tiles:
            break
        # aumenta o tile para reduzir a contagem aproximadamente proporcional à área
        factor = math.sqrt(len(centers) / float(max_tiles))
        tile_side_m *= factor
        centers, dlat, dlon = _make(tile_side_m)

    # fallback: se ainda exceder, faça corte determinístico
    if len(centers) > max_tiles:
        centers = centers[:max_tiles]

    return {
        "centers": centers,
        "tile_size_m": round(tile_side_m, 1),
        "tile_size_degrees": {"dlat": dlat, "dlon": dlon}
    }

