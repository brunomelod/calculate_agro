let map;
let drawnPolygon = null;
let polygonLayer = null;
let markers = [];
let coordinates = [];

function initMap() {
    map = L.map('map').setView([-23.5505, -46.6333], 13);
    
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© OpenStreetMap contributors',
        maxZoom: 19
    }).addTo(map);
    
    map.on('click', handleMapClick);
    
    updateAreaDisplay();
    
    const today = new Date().toISOString().split('T')[0];
    const oneYearAgo = new Date();
    oneYearAgo.setFullYear(oneYearAgo.getFullYear() - 1);
    const oneYearAgoStr = oneYearAgo.toISOString().split('T')[0];
    
    document.getElementById('startDate').value = oneYearAgoStr;
    document.getElementById('endDate').value = today;
}

function handleMapClick(e) {
    const { lat, lng } = e.latlng;
    
    coordinates.push([lat, lng]);
    
    if (markers.length > 0) {
        map.removeLayer(markers[markers.length - 1]);
    }
    
    const marker = L.marker([lat, lng], {
        icon: L.divIcon({
            className: 'custom-marker',
            html: `<div style="background: #4CAF50; width: 20px; height: 20px; border-radius: 50%; border: 3px solid white; box-shadow: 0 2px 4px rgba(0,0,0,0.3);"></div>`,
            iconSize: [20, 20]
        })
    }).addTo(map);
    
    markers.push(marker);
    
    if (coordinates.length >= 3) {
        updatePolygon();
    }
    
    updateAreaDisplay();
    updateCalculateButton();
}

function updatePolygon() {
    if (polygonLayer) {
        map.removeLayer(polygonLayer);
    }
    
    if (coordinates.length >= 3) {
        const closedCoords = [...coordinates, coordinates[0]];
        
        polygonLayer = L.polygon(closedCoords, {
            color: '#4CAF50',
            fillColor: '#4CAF50',
            fillOpacity: 0.3,
            weight: 2
        }).addTo(map);
    }
}

function clearArea() {
    coordinates = [];
    markers.forEach(marker => map.removeLayer(marker));
    markers = [];
    
    if (polygonLayer) {
        map.removeLayer(polygonLayer);
        polygonLayer = null;
    }
    
    if (window.myLocationMarker) {
        map.removeLayer(window.myLocationMarker);
        window.myLocationMarker = null;
    }
    
    document.getElementById('latitude').value = '';
    document.getElementById('longitude').value = '';
    document.getElementById('locationInfo').style.display = 'none';
    
    updateAreaDisplay();
    updateCalculateButton();
    document.getElementById('results').classList.add('hidden');
}

function calculateArea() {
    if (coordinates.length < 3) {
        return 0;
    }
    
    let area = 0;
    const n = coordinates.length;
    
    for (let i = 0; i < n; i++) {
        const j = (i + 1) % n;
        const lat1 = coordinates[i][0];
        const lon1 = coordinates[i][1];
        const lat2 = coordinates[j][0];
        const lon2 = coordinates[j][1];
        
        area += (lon2 - lon1) * (2 + Math.sin(lat1 * Math.PI / 180) + Math.sin(lat2 * Math.PI / 180));
    }
    
    area = Math.abs(area) * 6371000 * 6371000 / 2;
    return area / 10000;
}

function updateAreaDisplay() {
    const area = calculateArea();
    const areaDisplay = document.getElementById('areaDisplay');
    
    areaDisplay.textContent = `Área: ${area.toFixed(4)} ha`;
    areaDisplay.style.color = '#2d5016';
}

function updateCalculateButton() {
    const area = calculateArea();
    const btn = document.getElementById('calculateBtn');
    
    if (coordinates.length >= 3 && area > 0) {
        btn.disabled = false;
    } else {
        btn.disabled = true;
    }
}

async function calculateCarbonBalance(e) {
    e.preventDefault();
    
    const area = calculateArea();
    
    const clayFractionValue = document.getElementById('clayFraction').value;
    const temperatureValue = document.getElementById('temperature').value;
    const precipitationValue = document.getElementById('precipitation').value;
    
    const requestData = {
        coordinates: coordinates.map(c => ({ lat: c[0], lon: c[1] })),
        start_date: document.getElementById('startDate').value,
        end_date: document.getElementById('endDate').value,
        clay_fraction: clayFractionValue ? parseFloat(clayFractionValue) : null,
        temperature: temperatureValue ? parseFloat(temperatureValue) : null,
        precipitation: precipitationValue ? parseFloat(precipitationValue) : null
    };
    
    const resultsDiv = document.getElementById('results');
    resultsDiv.innerHTML = '<div class="loading">Calculando...</div>';
    resultsDiv.classList.remove('hidden');
    
    const btn = document.getElementById('calculateBtn');
    btn.disabled = true;
    btn.textContent = 'Calculando...';
    
    try {
        const response = await fetch('/api/calculate', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(requestData)
        });
        
        const data = await response.json();
        
        if (!response.ok) {
            throw new Error(data.detail || 'Erro ao calcular');
        }
        
        displayResults(data);
        
    } catch (error) {
        showError(error.message);
    } finally {
        btn.disabled = false;
        btn.textContent = 'Calcular Balanço de Carbono';
    }
}

function displayResults(data) {
    const resultsDiv = document.getElementById('results');
    
    const formatValue = (value) => {
        if (typeof value === 'number') {
            return value.toFixed(3);
        }
        return value;
    };
    
    const formatUncertainty = (uncertaintyData) => {
        if (!uncertaintyData) return '';
        return `
            <small style="color: #666; display: block; margin-top: 4px;">
                (±${uncertaintyData.uncertainty_pct}%, 95% CI: ${uncertaintyData.ci_95_lower} - ${uncertaintyData.ci_95_upper})
            </small>
        `;
    };
    
    const uncertainty = data.uncertainty || {};
    
    resultsDiv.innerHTML = `
        <h3>📊 Resultados do Cálculo</h3>
        <div class="result-item">
            <span class="result-label">Área:</span>
            <span class="result-value">${formatValue(data.area_hectares)} ha</span>
        </div>
        <div class="result-item">
            <span class="result-label">Biomassa:</span>
            <span class="result-value">${formatValue(data.biomass_t_ha)} t/ha${formatUncertainty(uncertainty.biomass_t_ha)}</span>
        </div>
        <div class="result-item">
            <span class="result-label">Entrada de Carbono:</span>
            <span class="result-value">${formatValue(data.carbon_input_tC_ha)} tC/ha${formatUncertainty(uncertainty.carbon_input_tC_ha)}</span>
        </div>
        <div class="result-item">
            <span class="result-label">Carbono Estabilizado:</span>
            <span class="result-value">${formatValue(data.stabilized_carbon_tC_ha)} tC/ha${formatUncertainty(uncertainty.stabilized_carbon_tC_ha)}</span>
        </div>
        <div class="result-item">
            <span class="result-label">Perda de Carbono:</span>
            <span class="result-value">${formatValue(data.carbon_loss_tC_ha)} tC/ha${formatUncertainty(uncertainty.carbon_loss_tC_ha)}</span>
        </div>
        <div class="result-item" style="border-top: 2px solid #4CAF50; padding-top: 10px; margin-top: 10px;">
            <span class="result-label"><strong>Δ SOC (Balanço Líquido):</strong></span>
            <span class="result-value"><strong>${formatValue(data.delta_soc_tC_ha)} tC/ha</strong>${formatUncertainty(uncertainty.delta_soc_tC_ha)}</span>
        </div>
        <div class="result-item" style="border-top: 2px solid #4CAF50; padding-top: 10px;">
            <span class="result-label"><strong>CO₂ Equivalente:</strong></span>
            <span class="result-value"><strong>${formatValue(data.co2e_t_ha)} tCO₂e/ha</strong>${formatUncertainty(uncertainty.co2e_t_ha)}</span>
        </div>
        ${uncertainty.delta_soc_tC_ha ? `
        <div style="margin-top: 15px; padding: 10px; background: #f5f5f5; border-radius: 5px; font-size: 0.9em; color: #666;">
            <strong>📈 Análise de Incerteza (Monte Carlo):</strong><br>
            Intervalos de confiança calculados usando 10.000 simulações Monte Carlo, 
            considerando incertezas nas fontes de dados (Sentinel-2, SoilGrids, TerraClimate) 
            e nos modelos utilizados.
        </div>
        ` : ''}
    `;
}

function showError(message) {
    const resultsDiv = document.getElementById('results');
    resultsDiv.innerHTML = `<div class="error">❌ ${message}</div>`;
    resultsDiv.classList.remove('hidden');
}

document.getElementById('clearBtn').addEventListener('click', clearArea);
document.getElementById('carbonForm').addEventListener('submit', calculateCarbonBalance);

document.getElementById('startDate').addEventListener('change', updateCalculateButton);
document.getElementById('endDate').addEventListener('change', updateCalculateButton);

async function getLocationName(lat, lon) {
    try {
        const response = await fetch(
            `https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}&zoom=10&addressdetails=1`,
            {
                headers: {
                    'User-Agent': 'CarbonBalanceCalculator/1.0'
                }
            }
        );
        const data = await response.json();
        
        if (data.address) {
            const parts = [];
            if (data.address.city) parts.push(data.address.city);
            else if (data.address.town) parts.push(data.address.town);
            else if (data.address.village) parts.push(data.address.village);
            else if (data.address.municipality) parts.push(data.address.municipality);
            
            if (data.address.state) parts.push(data.address.state);
            else if (data.address.region) parts.push(data.address.region);
            
            if (data.address.country) parts.push(data.address.country);
            
            return parts.length > 0 ? parts.join(', ') : (data.display_name || 'Localização não identificada');
        }
        return data.display_name || 'Localização não identificada';
    } catch (error) {
        console.error('Erro ao buscar localização:', error);
        return 'Erro ao identificar localização';
    }
}

async function useCoordinates() {
    const lat = parseFloat(document.getElementById('latitude').value);
    const lon = parseFloat(document.getElementById('longitude').value);
    
    if (isNaN(lat) || isNaN(lon)) {
        alert('Por favor, informe latitude e longitude válidas');
        return;
    }
    
    if (lat < -90 || lat > 90 || lon < -180 || lon > 180) {
        alert('Coordenadas inválidas. Latitude: -90 a 90, Longitude: -180 a 180');
        return;
    }
    
    const buffer = 0.001;
    coordinates = [
        [lat + buffer, lon - buffer],
        [lat + buffer, lon + buffer],
        [lat - buffer, lon + buffer],
        [lat - buffer, lon - buffer]
    ];
    
    if (polygonLayer) {
        map.removeLayer(polygonLayer);
    }
    markers.forEach(m => map.removeLayer(m));
    markers = [];
    
    map.setView([lat, lon], 15);
    
    updatePolygon();
    
    const locationInfo = document.getElementById('locationInfo');
    const locationName = document.getElementById('locationName');
    locationInfo.style.display = 'block';
    locationName.textContent = 'Carregando...';
    
    const name = await getLocationName(lat, lon);
    locationName.textContent = name;
    
    updateAreaDisplay();
    updateCalculateButton();
}

document.getElementById('useCoordinatesBtn').addEventListener('click', useCoordinates);

document.getElementById('latitude').addEventListener('keypress', function(e) {
    if (e.key === 'Enter') {
        e.preventDefault();
        useCoordinates();
    }
});

document.getElementById('longitude').addEventListener('keypress', function(e) {
    if (e.key === 'Enter') {
        e.preventDefault();
        useCoordinates();
    }
});

function getMyLocation() {
    if (!navigator.geolocation) {
        alert('Geolocalização não é suportada pelo seu navegador');
        return;
    }
    
    const btn = document.getElementById('myLocationBtn');
    btn.disabled = true;
    btn.textContent = '📍 Buscando...';
    
    navigator.geolocation.getCurrentPosition(
        function(position) {
            const lat = position.coords.latitude;
            const lon = position.coords.longitude;
            
            map.setView([lat, lon], 15);
            
            if (window.myLocationMarker) {
                map.removeLayer(window.myLocationMarker);
            }
            
            window.myLocationMarker = L.marker([lat, lon], {
                icon: L.divIcon({
                    className: 'my-location-marker',
                    html: `<div style="background: #2196F3; width: 24px; height: 24px; border-radius: 50%; border: 3px solid white; box-shadow: 0 2px 8px rgba(0,0,0,0.4);"></div>`,
                    iconSize: [24, 24]
                })
            }).addTo(map);
            
            getLocationName(lat, lon).then(name => {
                window.myLocationMarker.bindPopup(`📍 Sua localização<br>${name}`).openPopup();
            });
            
            btn.disabled = false;
            btn.textContent = '📍 Minha Localização';
        },
        function(error) {
            let message = 'Erro ao obter localização: ';
            switch(error.code) {
                case error.PERMISSION_DENIED:
                    message += 'Permissão negada pelo usuário';
                    break;
                case error.POSITION_UNAVAILABLE:
                    message += 'Localização indisponível';
                    break;
                case error.TIMEOUT:
                    message += 'Tempo de busca excedido';
                    break;
                default:
                    message += 'Erro desconhecido';
            }
            alert(message);
            btn.disabled = false;
            btn.textContent = '📍 Minha Localização';
        },
        {
            enableHighAccuracy: true,
            timeout: 10000,
            maximumAge: 0
        }
    );
}

document.getElementById('myLocationBtn').addEventListener('click', getMyLocation);

initMap();

