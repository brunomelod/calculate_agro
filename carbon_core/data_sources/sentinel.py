import json
from typing import Tuple, Optional, Dict
from datetime import datetime, timedelta
import requests
from oauthlib.oauth2 import BackendApplicationClient
from requests_oauthlib import OAuth2Session
import numpy as np
try:
    import rasterio
    from rasterio.io import MemoryFile
except ImportError:
    rasterio = None
    MemoryFile = None


class SentinelHubClient:
    TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
    API_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
    STATS_URL = "https://sh.dataspace.copernicus.eu/api/v1/statistics"

    # Classes SCL (Scene Classification) descartadas: sem dado, saturado,
    # sombra de nuvem, nuvem média/alta, cirrus, neve
    _SCL_INVALID = (0, 1, 3, 8, 9, 10, 11)
    
    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret
        self._token = None
        self._token_expires_at = None
    
    def _get_access_token(self) -> str:
        if (self._token and self._token_expires_at and 
            datetime.now() < self._token_expires_at - timedelta(seconds=60)):
            return self._token
        
        client = BackendApplicationClient(client_id=self.client_id)
        oauth = OAuth2Session(client=client)
        
        token_data = oauth.fetch_token(
            token_url=self.TOKEN_URL,
            client_id=self.client_id,
            client_secret=self.client_secret
        )
        
        self._token = token_data['access_token']
        expires_in = token_data.get('expires_in', 3600)
        self._token_expires_at = datetime.now() + timedelta(seconds=expires_in)
        
        return self._token
    
    def _create_ndvi_evalscript(self) -> str:
        return """
        //VERSION=3
        function setup() {
            return {
                input: ["B04", "B08", "dataMask"],
                output: { bands: 2, sampleType: SampleType.FLOAT32 }
            };
        }
        
        function evaluatePixel(sample) {
            let ndvi = (sample.B08 - sample.B04) / (sample.B08 + sample.B04);
            return [ndvi, sample.dataMask];
        }
        """
    
    def _create_aoi_polygon(
        self, 
        latitude: float, 
        longitude: float, 
        buffer_size: float = 0.01
    ) -> Dict:
        half_buffer = buffer_size / 2
        
        return {
            "type": "Polygon",
            "coordinates": [[
                [longitude - half_buffer, latitude - half_buffer],
                [longitude + half_buffer, latitude - half_buffer],
                [longitude + half_buffer, latitude + half_buffer],
                [longitude - half_buffer, latitude + half_buffer],
                [longitude - half_buffer, latitude - half_buffer]
            ]]
        }
    
    def _calculate_image_dimensions(
        self, 
        buffer_size: float, 
        resolution: int = 10
    ) -> Tuple[int, int]:
        size_meters = buffer_size * 111320
        pixels = int(size_meters / resolution)
        return pixels, pixels
    
    def _stats_evalscript(self) -> str:
        invalid = ",".join(str(c) for c in self._SCL_INVALID)
        return f"""
        //VERSION=3
        function setup() {{
            return {{
                input: [{{ bands: ["B04", "B08", "SCL", "dataMask"] }}],
                output: [
                    {{ id: "ndvi", bands: 1, sampleType: "FLOAT32" }},
                    {{ id: "dataMask", bands: 1 }}
                ]
            }};
        }}
        const INVALID = [{invalid}];
        function evaluatePixel(s) {{
            const ndvi = (s.B08 - s.B04) / (s.B08 + s.B04);
            const clear = INVALID.indexOf(s.SCL) === -1 && isFinite(ndvi) ? 1 : 0;
            return {{ ndvi: [ndvi], dataMask: [s.dataMask * clear] }};
        }}
        """

    def fetch_ndvi_timeseries(
        self,
        latitude: float,
        longitude: float,
        start_date: str,
        end_date: str,
        buffer_size: float = 0.01,
        interval: str = "P10D",
        min_valid_fraction: float = 0.3,
    ) -> Dict:
        """
        Série temporal de NDVI médio na área (Statistical API), com máscara de
        nuvem por pixel (SCL). O NDVI "do período" é a média das médias
        mensais, para não enviesar para os meses com mais céu limpo.
        """
        token = self._get_access_token()
        aoi = self._create_aoi_polygon(latitude, longitude, buffer_size)
        # ~10 m, limitado para áreas grandes (máx. ~400 px de lado)
        res = max(0.0001, buffer_size / 400.0)

        payload = {
            "input": {
                "bounds": {
                    "geometry": aoi,
                    "properties": {"crs": "http://www.opengis.net/def/crs/EPSG/0/4326"},
                },
                "data": [{
                    "type": "sentinel-2-l2a",
                    "dataFilter": {"maxCloudCoverage": 90},
                }],
            },
            "aggregation": {
                "timeRange": {"from": f"{start_date}T00:00:00Z", "to": f"{end_date}T23:59:59Z"},
                "aggregationInterval": {"of": interval},
                "evalscript": self._stats_evalscript(),
                "resx": res,
                "resy": res,
            },
            "calculations": {"default": {}},
        }
        response = requests.post(
            self.STATS_URL,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            data=json.dumps(payload),
            timeout=120,
        )
        if response.status_code != 200:
            raise Exception(f"Statistical API {response.status_code}: {response.text[:300]}")

        dates, values = [], []
        monthly: Dict[str, list] = {}
        for item in response.json().get("data", []):
            if item.get("error"):
                continue
            try:
                st = item["outputs"]["ndvi"]["bands"]["B0"]["stats"]
            except KeyError:
                continue
            total = st.get("sampleCount") or 0
            valid = total - (st.get("noDataCount") or 0)
            mean = st.get("mean")
            if not total or valid / total < min_valid_fraction or mean is None:
                continue
            try:
                mean = float(mean)
            except (TypeError, ValueError):
                continue
            if not np.isfinite(mean):
                continue
            day = item["interval"]["from"][:10]
            dates.append(day)
            values.append(round(mean, 3))
            monthly.setdefault(day[:7], []).append(mean)

        if not values:
            raise Exception(
                "Nenhuma observação sem nuvem no período. Aumente o período analisado."
            )

        month_means = [float(np.mean(v)) for v in monthly.values()]
        return {
            "ndvi_mean": round(float(np.mean(month_means)), 3),
            "ndvi_max": round(float(np.max(values)), 3),
            "ndvi_values": values,
            "dates": dates,
            "metadata": {
                "source": "sentinel_hub_statistical",
                "method": "média das médias mensais, máscara de nuvem SCL",
                "location": {"lat": latitude, "lon": longitude},
                "period": {"start": start_date, "end": end_date},
                "buffer_size_degrees": buffer_size,
                "interval": interval,
                "valid_observations": len(values),
                "months_with_data": len(month_means),
            },
        }

    def fetch_ndvi(
        self,
        latitude: float,
        longitude: float,
        start_date: str,
        end_date: str,
        buffer_size: float = 0.01,
        max_cloud_coverage: int = 20,
        resolution: int = 10
    ) -> Dict:
        token = self._get_access_token()
        aoi = self._create_aoi_polygon(latitude, longitude, buffer_size)
        width, height = self._calculate_image_dimensions(buffer_size, resolution)
        
        request_payload = {
            "input": {
                "bounds": {
                    "geometry": aoi
                },
                "data": [{
                    "type": "sentinel-2-l2a",
                    "dataFilter": {
                        "timeRange": {
                            "from": f"{start_date}T00:00:00Z",
                            "to": f"{end_date}T23:59:59Z"
                        },
                        "maxCloudCoverage": max_cloud_coverage,
                        "mosaickingOrder": "leastCC"
                    }
                }]
            },
            "output": {
                "width": width,
                "height": height,
                "responses": [{
                    "identifier": "default",
                    "format": {
                        "type": "image/tiff"
                    }
                }]
            },
            "evalscript": self._create_ndvi_evalscript()
        }
        
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }
        
        response = requests.post(
            self.API_URL,
            headers=headers,
            data=json.dumps(request_payload)
        )
        
        if response.status_code != 200:
            raise Exception(
                f"Erro na requisição ao Sentinel Hub: {response.status_code}\n"
                f"Resposta: {response.text}"
            )
        
        ndvi_data = self._process_ndvi_tiff(response.content)
        
        return {
            "ndvi_mean": ndvi_data["mean"],
            "ndvi_values": ndvi_data["values"],
            "dates": ndvi_data.get("dates", []),
            "metadata": {
                "source": "sentinel_hub",
                "location": {"lat": latitude, "lon": longitude},
                "period": {"start": start_date, "end": end_date},
                "buffer_size_degrees": buffer_size,
                "resolution_meters": resolution,
                "max_cloud_coverage": max_cloud_coverage,
                "image_dimensions": {"width": width, "height": height}
            }
        }
    
    def _process_ndvi_tiff(self, tiff_data: bytes) -> Dict:
        if not rasterio:
            raise ImportError(
                "Biblioteca 'rasterio' é necessária. Instale com: pip install rasterio"
            )
        
        with MemoryFile(tiff_data) as memfile:
            with memfile.open() as dataset:
                ndvi_array = dataset.read(1)
                # Band 2 pode não existir dependendo do servidor/format; trate como "tudo válido"
                if dataset.count >= 2:
                    data_mask = dataset.read(2)
                    data_mask = (data_mask == 1)
                else:
                    data_mask = np.ones_like(ndvi_array, dtype=bool)

                valid_mask = (
                    data_mask
                    & np.isfinite(ndvi_array)
                    & (ndvi_array >= -1)
                    & (ndvi_array <= 1)
                )
                valid_values = ndvi_array[valid_mask].flatten()
                
                if len(valid_values) == 0:
                    raise Exception(
                        "Sem pixels válidos de NDVI (dataMask=0). "
                        "Reduza a área, ajuste o período ou aumente maxCloudCoverage."
                    )
                
                mean_ndvi = float(np.mean(valid_values))
                sample_values = valid_values[::max(1, len(valid_values) // 10)].tolist()
                
                return {
                    "mean": round(mean_ndvi, 3),
                    "values": [round(float(v), 3) for v in sample_values[:10]],
                    "dates": []
                }


def fetch_ndvi_from_sentinel2(
    latitude: float,
    longitude: float,
    start_date: str,
    end_date: str,
    client_id: str,
    client_secret: str,
    buffer_size: float = 0.01,
    max_cloud_coverage: int = 20,
    resolution: int = 10
) -> Dict:
    """
    NDVI do período. Usa a série temporal (Statistical API) e, se ela falhar,
    cai para a imagem única menos nublada (Process API), avisando no metadata.
    """
    client = SentinelHubClient(client_id, client_secret)
    try:
        return client.fetch_ndvi_timeseries(
            latitude=latitude, longitude=longitude,
            start_date=start_date, end_date=end_date, buffer_size=buffer_size,
        )
    except Exception as e:
        result = client.fetch_ndvi(
            latitude=latitude, longitude=longitude, start_date=start_date, end_date=end_date,
            buffer_size=buffer_size, max_cloud_coverage=max_cloud_coverage, resolution=resolution,
        )
        result["ndvi_values"] = []   # eram pixels de uma única imagem, não série temporal
        result["metadata"]["source"] = "sentinel_hub_single_mosaic"
        result["metadata"]["fallback_reason"] = str(e)[:300]
        return result

