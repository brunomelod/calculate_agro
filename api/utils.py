import math
from typing import List, Tuple


def calculate_polygon_area(coordinates: List[Tuple[float, float]]) -> float:
    """
    Calcula a área de um polígono em coordenadas esféricas.
    Retorna a área em hectares.
    """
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

