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
    
    resultsDiv.innerHTML = `
        <h3>📊 Resultados do Cálculo</h3>
        <div class="result-item">
            <span class="result-label">Área:</span>
            <span class="result-value">${formatValue(data.area_hectares)} ha</span>
        </div>
        <div class="result-item">
            <span class="result-label">Biomassa:</span>
            <span class="result-value">${formatValue(data.biomass_t_ha)} t/ha</span>
        </div>
        <div class="result-item">
            <span class="result-label">Entrada de Carbono:</span>
            <span class="result-value">${formatValue(data.carbon_input_tC_ha)} tC/ha</span>
        </div>
        <div class="result-item">
            <span class="result-label">Carbono Estabilizado:</span>
            <span class="result-value">${formatValue(data.stabilized_carbon_tC_ha)} tC/ha</span>
        </div>
        <div class="result-item">
            <span class="result-label">Perda de Carbono:</span>
            <span class="result-value">${formatValue(data.carbon_loss_tC_ha)} tC/ha</span>
        </div>
        <div class="result-item">
            <span class="result-label">Δ SOC (Balanço Líquido):</span>
            <span class="result-value">${formatValue(data.delta_soc_tC_ha)} tC/ha</span>
        </div>
        <div class="result-item">
            <span class="result-label">CO₂ Equivalente:</span>
            <span class="result-value">${formatValue(data.co2e_t_ha)} tCO₂e/ha</span>
        </div>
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

initMap();

