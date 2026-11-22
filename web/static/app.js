'use strict';

/* =========================================================
   Carbon Balance — front-end
   ========================================================= */

const HARD_MAX_AREA_HA = 50000;
const EARTH_RADIUS_M = 6371000;

const CROP_LABELS = {
    generic: 'Genérico', soybean: 'Soja', corn: 'Milho', soy_corn: 'Soja + milho safrinha', soy_wheat: 'Soja + trigo',
    sugarcane: 'Cana-de-açúcar', coffee: 'Café', cotton: 'Algodão', rice: 'Arroz de sequeiro',
    rice_irrigated: 'Arroz irrigado', beans: 'Feijão', wheat: 'Trigo', sorghum: 'Sorgo', cassava: 'Mandioca',
    pasture: 'Pastagem', ilpf: 'Integração lavoura-pecuária', eucalyptus: 'Eucalipto'
};
const PASTURE_LABELS = {
    nominal: 'Pastagem em boa condição', high_intensity: 'Pastejo intenso', severely_degraded: 'Pastagem severamente degradada',
    improved: 'Pastagem melhorada'
};
const DOUBLE_CROPS = { soy_corn: ['Soja (safra)', 'Milho safrinha'], soy_wheat: ['Soja (verão)', 'Trigo (inverno)'] };
const BIOME_COLORS = { cerrado: '#c08a2e', amazonia: '#1f7a4d', mata_atlantica: '#2f9e44', caatinga: '#b5651d',
    pampa: '#7aa33a', pantanal: '#2a7fb8' };
const LU_COLORS = { native_forest: '#1f6f3f', native_open: '#8db45a', pasture: '#e6c35c', annual: '#d98c3f',
    perennial: '#a0522d', plantation: '#6b4f9e', other: '#adb5bd' };

const TILLAGE_LABELS = { conventional: 'Preparo convencional', reduced: 'Cultivo mínimo', no_till: 'Plantio direto' };
const UNTILLED_CROPS = new Set(['pasture', 'coffee', 'eucalyptus', 'rice_irrigated']);
const NO_YIELD_CROPS = new Set(['pasture', 'coffee', 'ilpf', 'eucalyptus']);
const TONNE_ONLY_CROPS = new Set(['sugarcane', 'cassava', 'cotton']);   // produtividade em t/ha
const LAB_UNIT_LABELS = { mo_pct: 'MO', mo_g_dm3: 'MO', c_pct: 'C org.', c_g_kg: 'C org.' };
const LAB_UNIT_SUFFIX = { mo_pct: '%', mo_g_dm3: 'g/dm³', c_pct: '%', c_g_kg: 'g/kg' };

function managementLabel(m, crop) {
    if (!m) return '–';
    crop = crop || state.lastResult?.request?.crop_type;
    if (crop === 'pasture') return PASTURE_LABELS[m.pasture_condition] || PASTURE_LABELS.nominal;
    const parts = [crop === 'rice_irrigated' ? 'Irrigado por inundação' : (UNTILLED_CROPS.has(crop) ? 'Sem revolvimento' : (TILLAGE_LABELS[m.tillage] || m.tillage))];
    if (m.cover_crop) parts.push('plantas de cobertura');
    if (m.organic_amendment) parts.push('adubação orgânica');
    return parts.join(' + ');
}

function readManagement(prefix) {
    const id = (name) => prefix ? `${prefix}${name[0].toUpperCase()}${name.slice(1)}` : name;
    return {
        tillage: $(id('tillage')).value,
        cover_crop: $(id('coverCrop')).checked,
        organic_amendment: $(id('organicAmendment')).checked,
        pasture_condition: $(id('pastureCondition')).value,
    };
}

const state = {
    map: null,
    baseLayers: {},
    coordinates: [],          // [[lat, lng], ...]
    vertexLayer: null,
    shapeLayer: null,
    tileLayerGroup: null,
    tileRectById: {},
    selectedTileId: null,
    myLocationMarker: null,
    lastResult: null,
    yieldUnit: 'sc_ha',
    loadingTimer: null,
};

const $ = (id) => document.getElementById(id);

/* ---------- Utils ---------- */

function escapeHtml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

const nf = (digits) => new Intl.NumberFormat('pt-BR', {
    minimumFractionDigits: digits, maximumFractionDigits: digits
});
const fmt = (v, digits = 2) => (typeof v === 'number' && isFinite(v)) ? nf(digits).format(v) : '–';

function fmtArea(ha) {
    if (!ha) return '0 ha';
    if (ha < 1) return `${fmt(ha * 10000, 0)} m²`;
    if (ha < 100) return `${fmt(ha, 2)} ha`;
    return `${fmt(ha, 0)} ha`;
}

function toast(message, type = 'info', ms = 3500) {
    const el = $('toast');
    el.textContent = message;
    el.className = `toast ${type === 'error' ? 'error' : ''}`;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.add('hidden'), ms);
}

function isoDate(d) {
    const tz = d.getTimezoneOffset() * 60000;
    return new Date(d - tz).toISOString().slice(0, 10);
}

/* ---------- Área (geodésica, em radianos) ---------- */

function polygonAreaHa(coords) {
    if (coords.length < 3) return 0;
    const rad = Math.PI / 180;
    let sum = 0;
    for (let i = 0; i < coords.length; i++) {
        const [lat1, lon1] = coords[i];
        const [lat2, lon2] = coords[(i + 1) % coords.length];
        sum += (lon2 - lon1) * rad * (2 + Math.sin(lat1 * rad) + Math.sin(lat2 * rad));
    }
    return Math.abs(sum) * EARTH_RADIUS_M * EARTH_RADIUS_M / 2 / 10000;
}

/* ---------- Mapa ---------- */

function initMap() {
    state.map = L.map('map', { zoomControl: true }).setView([-15.78, -47.93], 5);

    state.baseLayers.street = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '© OpenStreetMap contributors',
        maxZoom: 19
    }).addTo(state.map);

    state.baseLayers.satellite = L.tileLayer(
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
            attribution: 'Imagens © Esri, Maxar, Earthstar Geographics',
            maxZoom: 19
        });

    state.baseLayers.labels = L.tileLayer(
        'https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}', {
            maxZoom: 19, pane: 'overlayPane'
        });

    state.tileLayerGroup = L.layerGroup().addTo(state.map);
    state.vertexLayer = L.layerGroup().addTo(state.map);

    L.control.scale({ imperial: false, position: 'bottomleft', maxWidth: 120 }).addTo(state.map);
    const CoordsControl = L.Control.extend({
        options: { position: 'bottomleft' },
        onAdd: () => { const el = $('mapCoords'); L.DomEvent.disableClickPropagation(el); return el; }
    });
    new CoordsControl().addTo(state.map);
    state.map.on('mousemove', (e) => {
        $('mapCoords').textContent = `${e.latlng.lat.toFixed(5)}, ${e.latlng.lng.toFixed(5)}`;
    });
    state.map.on('mouseout', () => { $('mapCoords').textContent = '–'; });

    state.map.getContainer().classList.add('drawing');
    state.map.on('click', (e) => addVertex(e.latlng.lat, e.latlng.lng));

    document.querySelectorAll('.layer-btn').forEach(btn => {
        btn.addEventListener('click', () => setBaseLayer(btn.dataset.layer));
    });
}

function setBaseLayer(name) {
    const wanted = name === 'hybrid' ? ['satellite', 'labels'] : [name];
    Object.entries(state.baseLayers).forEach(([key, layer]) => {
        if (wanted.includes(key)) layer.addTo(state.map);
        else state.map.removeLayer(layer);
    });
    state.baseLayers.street.bringToBack?.();
    document.querySelectorAll('.layer-btn').forEach(b => b.classList.toggle('active', b.dataset.layer === name));
}

function addVertex(lat, lng) {
    state.coordinates.push([lat, lng]);
    redrawShape();
}

function undoVertex() {
    if (!state.coordinates.length) return;
    state.coordinates.pop();
    redrawShape();
}

function redrawShape() {
    const { map, coordinates } = state;
    state.vertexLayer.clearLayers();
    if (state.shapeLayer) { map.removeLayer(state.shapeLayer); state.shapeLayer = null; }

    if (coordinates.length >= 3) {
        state.shapeLayer = L.polygon(coordinates, {
            color: '#23853a', weight: 2.5, fillColor: '#2f9e44', fillOpacity: 0.18
        }).addTo(map);
    } else if (coordinates.length === 2) {
        state.shapeLayer = L.polyline(coordinates, { color: '#23853a', weight: 2.5, dashArray: '6 6' }).addTo(map);
    }

    if (coordinates.length >= 3) {
        const c = state.shapeLayer.getBounds().getCenter();
        L.marker(c, {
            interactive: false,
            icon: L.divIcon({ className: '', html: `<span class="area-label-marker">${fmtArea(polygonAreaHa(coordinates))}</span>`, iconSize: [0, 0] })
        }).addTo(state.vertexLayer);
    }

    coordinates.forEach(([lat, lng], i) => {
        L.marker([lat, lng], {
            interactive: false,
            icon: L.divIcon({
                className: '',
                html: `<div class="vertex-marker ${i === 0 ? 'first' : ''}"></div>`,
                iconSize: [14, 14],
                iconAnchor: [7, 7]
            })
        }).addTo(state.vertexLayer);
    });

    updateAreaUI();
}

function clearArea() {
    state.coordinates = [];
    redrawShape();
    if (state.myLocationMarker) { state.map.removeLayer(state.myLocationMarker); state.myLocationMarker = null; }
    $('latitude').value = '';
    $('longitude').value = '';
    $('locationInfo').classList.add('hidden');
    clearTiles();
    closeResults();
}

function clearTiles() {
    state.tileLayerGroup.clearLayers();
    state.tileRectById = {};
    state.selectedTileId = null;
    $('mapLegend').classList.add('hidden');
}

/* ---------- UI de estado ---------- */

function updateAreaUI() {
    const n = state.coordinates.length;
    const area = polygonAreaHa(state.coordinates);
    const tooBig = area > HARD_MAX_AREA_HA;

    $('areaDisplay').textContent = fmtArea(area);
    $('vertexCount').textContent = `${n} ${n === 1 ? 'ponto' : 'pontos'}`;
    document.querySelector('.area-stat').classList.toggle('invalid', tooBig);

    const warn = $('areaWarning');
    if (tooBig) {
        warn.textContent = `Área acima do máximo de ${fmt(HARD_MAX_AREA_HA, 0)} ha. Reduza o polígono ou divida em talhões.`;
        warn.classList.remove('hidden');
    } else {
        warn.classList.add('hidden');
    }

    $('undoBtn').disabled = n === 0;
    $('clearBtn').disabled = n === 0;

    const hint = $('mapHintText');
    if (n === 0) hint.textContent = 'Clique no mapa para começar a desenhar a área';
    else if (n < 3) hint.textContent = `Adicione mais ${3 - n} ${3 - n === 1 ? 'ponto' : 'pontos'} para fechar o polígono`;
    else hint.textContent = 'Polígono pronto · continue clicando para refinar';
    $('mapHint').classList.toggle('ready', n >= 3);
    $('fitAreaBtn').disabled = n < 3;

    document.querySelector('.step[data-step="1"]').classList.toggle('done', n >= 3 && !tooBig);
    validateForm();
}

function validateDates() {
    const start = $('startDate').value;
    const end = $('endDate').value;
    const err = $('dateError');
    let msg = '';
    if (!start || !end) msg = 'Informe as duas datas.';
    else if (start >= end) msg = 'A data inicial deve ser anterior à final.';
    else if (end > isoDate(new Date())) msg = 'A data final não pode estar no futuro.';

    err.textContent = msg;
    err.classList.toggle('hidden', !msg);
    $('startDate').classList.toggle('invalid', !!msg && !!start);
    $('endDate').classList.toggle('invalid', !!msg && !!end);
    document.querySelector('.step[data-step="2"]').classList.toggle('done', !msg);
    return !msg;
}

function validateForm() {
    const area = polygonAreaHa(state.coordinates);
    const hasArea = state.coordinates.length >= 3 && area > 0;
    const areaOk = hasArea && area <= HARD_MAX_AREA_HA;
    const datesOk = validateDates();

    const btn = $('calculateBtn');
    if (!btn.classList.contains('loading')) btn.disabled = !(areaOk && datesOk);

    const hint = $('submitHint');
    if (!hasArea) hint.textContent = 'Marque pelo menos 3 pontos no mapa.';
    else if (!areaOk) hint.textContent = 'Área grande demais para processar.';
    else if (!datesOk) hint.textContent = 'Corrija o período de análise.';
    else hint.textContent = `${fmtArea(area)} · ${CROP_LABELS[$('cropType').value] || ''} · ${getMode() === 'tiles' ? 'modo robusto' : 'modo rápido'}`;
}

function getMode() {
    return document.querySelector('input[name="analysisMode"]:checked')?.value || 'center';
}

function updateModeUI() {
    $('tilesOptions').classList.toggle('hidden', getMode() !== 'tiles');
    document.querySelector('.step[data-step="4"]').classList.add('done');
    validateForm();
}

function updateManagementUI() {
    const crop = $('cropType').value;
    const untilled = UNTILLED_CROPS.has(crop);
    const pasture = crop === 'pasture';
    ['tillage', 'scTillage'].forEach(id => {
        $(id).disabled = untilled;
        if (untilled) $(id).value = 'no_till';
        $(id).closest('.field').classList.toggle('hidden', pasture);
    });
    document.querySelectorAll('.pasture-field').forEach(el => el.classList.toggle('hidden', !pasture));
    document.querySelectorAll('.crop-only').forEach(el => el.classList.toggle('hidden', pasture));
    $('tillageNote').textContent = crop === 'rice_irrigated'
        ? 'Arroz irrigado: decomposição mais lenta nos meses de lâmina d\'água; o IPCC não aplica fatores de preparo.'
        : 'Culturas perenes, eucalipto e pastagens: solo considerado sem revolvimento.';
    $('tillageNote').classList.toggle('hidden', !untilled || pasture);
    $('mgmtScenario').classList.toggle('hidden', !$('scenarioToggle').checked);
    $('scenarioYearsOut').textContent = `${$('scenarioYears').value} anos`;
    document.querySelector('.step[data-step="3"]').classList.add('done');
    updateFarmerUI();
}

function setYieldUnit(unit) {
    state.yieldUnit = unit;
    document.querySelectorAll('.seg-btn[data-unit]').forEach(b => b.classList.toggle('active', b.dataset.unit === unit));
    $('yieldMain').placeholder = unit === 'sc_ha' ? 'Ex.: 65' : 'Ex.: 3,9';
    $('yieldSecond').placeholder = unit === 'sc_ha' ? 'Ex.: 110' : 'Ex.: 6,6';
}

function updateFarmerUI() {
    const crop = $('cropType').value;
    const noYield = NO_YIELD_CROPS.has(crop);
    $('yieldBlock').classList.toggle('hidden', noYield);
    $('yieldNA').classList.toggle('hidden', !noYield);
    const double = DOUBLE_CROPS[crop];
    $('yieldSecondField').classList.toggle('hidden', !double);
    if (double) $('yieldSecondLabel').textContent = double[1];
    $('yieldMainLabel').textContent = double ? double[0] : (crop === 'sugarcane' ? 'Cana (t colmos/ha)' : (CROP_LABELS[crop] || 'Cultura principal'));
    const tonneOnly = TONNE_ONLY_CROPS.has(crop);
    document.querySelector('.seg-btn[data-unit="sc_ha"]').disabled = tonneOnly;
    if (tonneOnly && state.yieldUnit !== 't_ha') setYieldUnit('t_ha');

    const vol = $('labUnit').value === 'mo_g_dm3';
    $('labDensity').disabled = vol;
    if (vol) $('labDensity').value = '';
    $('labDensity').placeholder = vol ? 'Não precisa' : 'Estimar';

    const filled = ['yieldMain', 'labValue', 'clayPct'].filter(id => $(id).value !== '' && !$(id).closest('.hidden')).length;
    const badge = $('farmerBadge');
    badge.textContent = filled ? `${filled} informado${filled > 1 ? 's' : ''}` : 'opcional';
    badge.className = `pill ${filled ? 'pill-warn' : 'pill-soft'}`;
}

function setPeriod(months) {
    const end = new Date();
    const start = new Date();
    start.setMonth(start.getMonth() - months);
    $('startDate').value = isoDate(start);
    $('endDate').value = isoDate(end);
    document.querySelectorAll('.chip[data-months]').forEach(c =>
        c.classList.toggle('active', Number(c.dataset.months) === months));
    validateForm();
}

function updateAdvancedBadge() {
    const manual = ['socStock', 'temperature', 'precipitation'].filter(id => $(id).value !== '').length;
    const badge = $('advancedBadge');
    badge.textContent = manual ? `${manual} manual` : 'Automático';
    badge.className = `pill ${manual ? 'pill-warn' : 'pill-soft'}`;
}

/* ---------- Cálculo ---------- */

function readOptionalNumber(id, min, max) {
    const raw = $(id).value.trim();
    if (raw === '') return null;
    const v = parseFloat(raw);
    if (isNaN(v) || v < min || v > max) {
        $(id).classList.add('invalid');
        throw new Error(`Valor inválido em "${$(id).closest('.field').querySelector('span').textContent}" (${min} a ${max}).`);
    }
    $(id).classList.remove('invalid');
    return v;
}

async function calculateCarbonBalance(e) {
    e.preventDefault();
    if ($('calculateBtn').disabled) return;

    let payload;
    try {
        const maxTiles = parseInt($('maxTiles').value, 10);
        payload = {
            coordinates: state.coordinates.map(([lat, lon]) => ({ lat, lon })),
            start_date: $('startDate').value,
            end_date: $('endDate').value,
            crop_type: $('cropType').value || 'generic',
            analysis_mode: getMode(),
            max_tiles: isNaN(maxTiles) ? 25 : Math.max(1, Math.min(49, maxTiles)),
            clay_fraction: (() => { const c = readOptionalNumber('clayPct', 0, 100); return c === null ? null : c / 100; })(),
            temperature: readOptionalNumber('temperature', -30, 50),
            precipitation: readOptionalNumber('precipitation', 0, 10000),
            soc_stock: readOptionalNumber('socStock', 1, 500),
            management: readManagement(''),
            scenario: $('scenarioToggle').checked ? readManagement('sc') : null,
            scenario_years: parseInt($('scenarioYears').value, 10) || 20,
        };
        const crop = $('cropType').value;
        if (!NO_YIELD_CROPS.has(crop)) {
            const maxY = state.yieldUnit === 'sc_ha' ? 300 : 200;
            payload.yield_main = readOptionalNumber('yieldMain', 0.1, maxY);
            payload.yield_second = DOUBLE_CROPS[crop] ? readOptionalNumber('yieldSecond', 0.1, maxY) : null;
            payload.yield_unit = state.yieldUnit;
            if (payload.yield_second && !payload.yield_main) throw new Error('Informe também a produtividade da soja.');
        }
        const labValue = readOptionalNumber('labValue', 0.01, 250);
        if (labValue !== null) {
            payload.soil_lab = {
                value: labValue,
                unit: $('labUnit').value,
                depth_cm: readOptionalNumber('labDepth', 5, 100) || 20,
                bulk_density: $('labDensity').disabled ? null : readOptionalNumber('labDensity', 0.5, 2),
            };
        }
    } catch (err) {
        if (document.querySelector('.disclosure input.invalid')) $('advancedBadge').closest('details').open = true;
        document.querySelector('input.invalid')?.scrollIntoView({ block: 'center', behavior: 'smooth' });
        toast(err.message, 'error');
        return;
    }

    setLoading(true, payload.analysis_mode);

    try {
        const response = await fetch('/api/calculate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        let data;
        try { data = await response.json(); } catch { data = {}; }

        if (!response.ok) {
            const detail = Array.isArray(data.detail)
                ? data.detail.map(d => d.msg).join('; ')
                : data.detail;
            throw new Error(detail || `Erro ${response.status} ao calcular`);
        }

        state.lastResult = { request: payload, response: data, at: new Date().toISOString() };
        displayResults(data);
    } catch (err) {
        showError(err.message || 'Falha de conexão com o servidor.');
    } finally {
        setLoading(false);
    }
}

function setLoading(on, mode) {
    const btn = $('calculateBtn');
    btn.classList.toggle('loading', on);
    btn.querySelector('.btn-label').textContent = on ? 'Calculando…' : 'Calcular balanço de carbono';
    clearInterval(state.loadingTimer);

    if (!on) { validateForm(); return; }
    btn.disabled = true;

    const steps = [
        'Buscando imagens Sentinel-2',
        'Calculando NDVI',
        'Obtendo solo e clima (GEE)',
        'Simulação Monte Carlo',
    ];
    if (mode === 'tiles') steps.splice(3, 0, 'Processando cada tile');

    openResults('Calculando…');
    $('downloadBtn').classList.add('hidden');
    $('resultsBody').innerHTML = `
        <div class="loading-state">
            <div class="loader"></div>
            <ul class="loading-steps">${steps.map((s, i) => `<li class="${i === 0 ? 'active' : ''}">${s}</li>`).join('')}</ul>
            <p class="muted small">${mode === 'tiles' ? 'O modo robusto pode levar alguns minutos.' : 'Isso costuma levar de 10 a 60 segundos.'}</p>
        </div>
        <div class="skeleton" style="width:70%"></div>
        <div class="skeleton" style="width:90%"></div>
        <div class="skeleton" style="width:55%"></div>`;

    let i = 0;
    state.loadingTimer = setInterval(() => {
        const items = document.querySelectorAll('.loading-steps li');
        if (!items.length || i >= items.length - 1) { clearInterval(state.loadingTimer); return; }
        items[i].classList.replace('active', 'done');
        i++;
        items[i].classList.add('active');
    }, mode === 'tiles' ? 9000 : 4500);
}

/* ---------- Resultados ---------- */

function openResults(title) {
    $('resultsTitle').textContent = title;
    $('results').classList.remove('hidden');
}

function closeResults() {
    $('results').classList.add('hidden');
}

const ciText = (u, digits = 2) => u
    ? `IC 95%: ${fmt(u.ci_95_lower, digits)} a ${fmt(u.ci_95_upper, digits)} · ±${fmt(u.uncertainty_pct, 1)}%`
    : '';

function heroHtml({ delta, co2e, area, uDelta, label }) {
    const totalCo2 = (typeof co2e === 'number' && typeof area === 'number') ? co2e * area : null;
    return `
      <div class="kpi-hero ${delta < 0 ? 'negative' : ''}">
        <div class="kpi-hero-label">${label}</div>
        <div class="kpi-hero-value">${fmt(co2e, 2)}<span class="kpi-hero-unit">tCO₂e/ha/ano</span></div>
        ${uDelta ? `<div class="kpi-hero-ci">${escapeHtml(ciText(uDelta.co2e, 2))}</div>` : ''}
        <div class="kpi-hero-split">
          <div>
            <div class="kpi-mini-label">ΔSOC</div>
            <div class="kpi-mini-value">${fmt(delta, 3)} tC/ha</div>
          </div>
          <div>
            <div class="kpi-mini-label">Total na área (${fmtArea(area)})</div>
            <div class="kpi-mini-value">${fmt(totalCo2, totalCo2 !== null && Math.abs(totalCo2) < 100 ? 2 : 0)} tCO₂e</div>
          </div>
        </div>
      </div>`;
}

function flowHtml(data, u) {
    const input = Number(data.carbon_input_tC_ha);
    const loss = Number(data.carbon_loss_tC_ha);
    const delta = Number(data.delta_soc_tC_ha);
    const max = Math.max(Math.abs(input) || 0, Math.abs(loss) || 0, 0.0001);
    const bd = data.input_breakdown;
    const row = (name, v, cls, sub, ukey) => `
        <div class="flow-row">
          <span class="flow-name">${name}</span>
          <span class="flow-val">${fmt(v, 2)}<small>tC/ha</small></span>
          <div class="flow-bar ${cls}"><span style="width:${Math.max(2, Math.abs(v) / max * 100)}%"></span></div>
          ${sub ? `<span class="flow-ci">${sub}</span>` : ''}
          ${u?.[ukey] ? `<span class="flow-ci">${escapeHtml(ciText(u[ukey], 2))}</span>` : ''}
        </div>`;
    const inputSub = bd
        ? `Palhada ${fmt(bd.residue_tC_ha, 2)} · raízes ${fmt(bd.root_tC_ha, 2)} · exsudatos ${fmt(bd.rhizodeposition_tC_ha, 2)}`
        : '';
    return `
      <div>
        <div class="section-title">Balanço do 1º ano (0–30 cm)</div>
        <div class="flow">
          ${row('Entrada de carbono no solo', input, 'input', inputSub, 'carbon_input_tC_ha')}
          ${row('Respiração do solo (CO₂ liberado)', loss, 'loss', '', 'carbon_loss_tC_ha')}
          ${row(delta >= 0 ? 'Balanço: carbono acumulado' : 'Balanço: carbono perdido', delta, delta >= 0 ? 'stab' : 'loss', '', 'delta_soc_tC_ha')}
        </div>
      </div>`;
}

function soilKpisHtml(data) {
    const pct = data.soc_stock_change_pct_yr;
    return `
      <div class="kpi-grid">
        <div class="kpi"><div class="kpi-label">Estoque de C atual (0–30 cm)</div>
          <div class="kpi-value">${fmt(data.soc_stock_initial_tC_ha, 1)} <small class="kpi-sub">tC/ha</small></div></div>
        <div class="kpi"><div class="kpi-label">Variação do estoque</div>
          <div class="kpi-value">${typeof pct === 'number' ? (pct > 0 ? '+' : '') + fmt(pct, 2) + '%' : '–'} <small class="kpi-sub">ao ano</small></div></div>
        <div class="kpi"><div class="kpi-label">Biomassa aérea · ${data.biomass_source === 'yield' ? 'produtividade' : 'satélite'}</div>
          <div class="kpi-value">${fmt(data.biomass_t_ha, 1)} <small class="kpi-sub">t MS/ha</small></div></div>
        <div class="kpi"><div class="kpi-label">NDVI médio</div>
          <div class="kpi-value">${fmt(data.ndvi_mean, 2)}</div></div>
      </div>`;
}

function trajectoryChart(traj) {
    const base = traj?.baseline_tC_ha || [];
    const scen = traj?.scenario_tC_ha || null;
    if (base.length < 2) return '';
    const all = base.concat(scen || []);
    let min = Math.min(...all), max = Math.max(...all);
    const padV = (max - min) * 0.12 || 1;
    min -= padV; max += padV;
    const W = 360, H = 150, L = 34, R = 8, T = 8, B = 20;
    const x = (i) => L + i * (W - L - R) / (base.length - 1);
    const y = (v) => T + (max - v) / (max - min) * (H - T - B);
    const path = (arr) => arr.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
    const ticks = [min + padV, (min + max) / 2, max - padV];
    const years = traj.years || base.map((_, i) => i);
    const last = years[years.length - 1];
    return `
      <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Projeção do estoque de carbono">
        ${ticks.map(t => `<line x1="${L}" x2="${W - R}" y1="${y(t)}" y2="${y(t)}" stroke="#e3e8e1"/>
          <text x="${L - 6}" y="${y(t) + 3.5}" font-size="10" text-anchor="end" fill="#7c887e">${fmt(t, 0)}</text>`).join('')}
        <text x="${L}" y="${H - 5}" font-size="10" fill="#7c887e">hoje</text>
        <text x="${W - R}" y="${H - 5}" font-size="10" text-anchor="end" fill="#7c887e">${last} anos</text>
        ${scen ? `<path d="${path(base)} L${x(base.length - 1)},${y(scen[scen.length - 1])} ${scen.slice().reverse().map((v, i) => `L${x(scen.length - 1 - i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')} Z" fill="#1c6dd0" fill-opacity=".08"/>` : ''}
        <path d="${path(base)}" fill="none" stroke="#7c887e" stroke-width="2" stroke-dasharray="${scen ? '5 4' : ''}"/>
        ${scen ? `<path d="${path(scen)}" fill="none" stroke="#1c6dd0" stroke-width="2.5"/>` : ''}
      </svg>`;
}

function scenarioHtml(data, area) {
    const traj = data.trajectory;
    const sc = data.scenario;
    const u = data.uncertainty || {};
    const mUsed = data.management_used;
    if (!traj) return '';

    if (!sc) {
        return `
          <div>
            <div class="section-title">Projeção do estoque · manejo atual</div>
            <div class="spark-wrap">${trajectoryChart(traj)}</div>
          </div>`;
    }

    const perYear = sc.additional_tCO2e_ha_yr;
    const total = sc.additional_tCO2e_ha;
    const totalArea = typeof total === 'number' && typeof area === 'number' ? total * area : null;
    const ci = u.scenario_additional_tCO2e_ha_yr;
    const positive = perYear >= 0;
    return `
      <div class="scenario-card">
        <div class="section-title" style="margin:0;color:#1c6dd0">Se mudar o manejo</div>
        <div>
          <div class="scenario-big">${positive ? '+' : ''}${fmt(perYear, 2)}<small>tCO₂e/ha/ano</small></div>
          <div class="scenario-sub">${positive ? 'adicionais' : 'a menos'} em relação ao manejo atual, média de ${sc.years} anos${ci ? ` · IC 95%: ${fmt(ci.ci_95_lower, 2)} a ${fmt(ci.ci_95_upper, 2)}` : ''}</div>
        </div>
        <div class="kpi-grid">
          <div class="kpi"><div class="kpi-label">Total em ${sc.years} anos</div><div class="kpi-value">${fmt(total, 1)} <small class="kpi-sub">tCO₂e/ha</small></div></div>
          <div class="kpi"><div class="kpi-label">Na área toda</div><div class="kpi-value">${fmt(totalArea, totalArea !== null && Math.abs(totalArea) < 100 ? 1 : 0)} <small class="kpi-sub">tCO₂e</small></div></div>
        </div>
        ${trajectoryChart(traj)}
        <div class="chart-legend">
          <span><i style="background:#7c887e"></i>Atual: ${escapeHtml(managementLabel(mUsed))}</span>
          <span><i style="background:#1c6dd0"></i>Cenário: ${escapeHtml(managementLabel(sc.management))}</span>
        </div>
        <span class="muted small">Estoque de C no solo (tC/ha, 0–30 cm). Potencial técnico estimado; não equivale a crédito de carbono certificado.</span>
      </div>`;
}

function sparklineHtml(ts, meanNdvi) {
    const values = (ts?.values || []).map(Number).filter(v => isFinite(v));
    if (values.length < 2) return '';
    const dates = ts.dates || [];
    const W = 360, H = 70, pad = 4;
    const min = Math.min(...values), max = Math.max(...values);
    const range = max - min || 1;
    const pts = values.map((v, i) => [
        pad + i * (W - 2 * pad) / (values.length - 1),
        H - pad - (v - min) / range * (H - 2 * pad)
    ]);
    const line = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
    const area = `${line} L${pts[pts.length - 1][0].toFixed(1)},${H} L${pts[0][0].toFixed(1)},${H} Z`;
    const avg = isFinite(meanNdvi) ? meanNdvi : values.reduce((a, b) => a + b, 0) / values.length;

    return `
      <div>
        <div class="section-title">NDVI no período</div>
        <div class="spark-wrap">
          <div class="spark-meta">
            <span>Média <strong>${fmt(avg, 3)}</strong></span>
            <span>Mín <strong>${fmt(min, 2)}</strong> · Máx <strong>${fmt(max, 2)}</strong></span>
          </div>
          <svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Série temporal de NDVI">
            <defs><linearGradient id="sparkFill" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stop-color="#2f9e44" stop-opacity=".28"/><stop offset="1" stop-color="#2f9e44" stop-opacity="0"/>
            </linearGradient></defs>
            <path d="${area}" fill="url(#sparkFill)"/>
            <path d="${line}" fill="none" stroke="#23853a" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
          </svg>
          <div class="spark-axis"><span>${escapeHtml(dates[0] || '')}</span><span>${escapeHtml(dates[dates.length - 1] || '')}</span></div>
        </div>
      </div>`;
}

const SOIL_SOURCE_LABELS = {
    mapbiomas_solo: 'MapBiomas Solo (30 m)', soilgrids_250m: 'SoilGrids (250 m)', 'mapbiomas_solo+soilgrids': 'MapBiomas Solo + SoilGrids',
    lab: 'Laudo de laboratório', manual: 'Informado', default: 'Valor padrão'
};
const NDVI_SOURCE_LABELS = { sentinel2: 'Sentinel-2', 'sentinel2+landsat': 'Sentinel-2 + Landsat 8/9', landsat: 'Landsat 8/9' };

function regimeLabel(region, mu) {
    const t = region?.temperature_regime_label || 'Tropical';
    return `${t} ${(region?.moisture_regime || mu?.climate_zone) === 'dry' ? 'seco' : 'úmido'}`;
}

function landUseStripHtml(lu) {
    if (!lu || !Array.isArray(lu.segments) || !lu.segments.length) return '';
    const y0 = lu.years[0], y1 = lu.years[lu.years.length - 1];
    const span = Math.max(1, y1 - y0 + 1);
    const segs = lu.segments.map(s => {
        const w = (s.end - s.start + 1) / span * 100;
        return `<i style="width:${w.toFixed(2)}%;background:${LU_COLORS[s.group] || '#adb5bd'}" title="${escapeHtml(s.label)}: ${s.start}–${s.end}"></i>`;
    }).join('');
    const legend = [...new Map(lu.segments.map(s => [s.group, s])).values()]
        .map(s => `<span><i style="background:${LU_COLORS[s.group]}"></i>${escapeHtml(s.label)}</span>`).join('');
    const conv = lu.conversion_year ? `<div class="lu-conv ${lu.recent_conversion ? 'warn' : ''}">Abertura da vegetação nativa em <strong>${lu.conversion_year}</strong>${lu.recent_conversion ? ' · solo ainda em transição' : ''}</div>` : '';
    return `
      <div class="lu-strip" role="img" aria-label="Uso da terra de ${y0} a ${y1}">${segs}</div>
      <div class="lu-axis"><span>${y0}</span><span>${y1}</span></div>
      <div class="chart-legend lu-legend">${legend}</div>
      ${conv}`;
}

function socHistoryHtml(h) {
    const vals = (h?.values_tC_ha || []).map(Number);
    if (vals.length < 3) return '';
    const W = 360, H = 46, pad = 4;
    let min = Math.min(...vals), max = Math.max(...vals);
    if (max - min < 2) { const m = (max + min) / 2; min = m - 1; max = m + 1; }
    const pts = vals.map((v, i) => `${i ? 'L' : 'M'}${(pad + i * (W - 2 * pad) / (vals.length - 1)).toFixed(1)},${(H - pad - (v - min) / (max - min) * (H - 2 * pad)).toFixed(1)}`).join(' ');
    const slope = h.slope_last_years_tC_ha_yr;
    return `
      <div class="soc-hist">
        <div class="spark-meta"><span>Carbono do solo (MapBiomas Solo) ${h.years[0]}–${h.years[h.years.length - 1]}</span>
          <span>Últimos ${h.window_years} anos: <strong>${slope > 0 ? '+' : ''}${fmt(slope, 2)} tC/ha/ano</strong></span></div>
        <svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><path d="${pts}" fill="none" stroke="#8a5a2b" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
      </div>`;
}

function regionHtml(r) {
    const reg = r.region;
    if (!reg) return '';
    const status = reg.calibration_status;
    const badge = status === 'calibrated'
        ? '<span class="pill pill-soft">Calibrado com experimentos locais</span>'
        : '<span class="pill pill-warn">Calibração do Cerrado · incerteza ampliada</span>';
    const color = BIOME_COLORS[reg.biome] || '#7c887e';
    return `
      <div class="region-card">
        <div class="region-head">
          <span class="biome-dot" style="background:${color}"></span>
          <div>
            <div class="region-title">Bioma ${escapeHtml(reg.biome_label || 'não identificado')}</div>
            <div class="muted small">${escapeHtml(regimeLabel(reg, r.management_used))}${reg.elevation_m != null ? ` · ${fmt(reg.elevation_m, 0)} m de altitude` : ''}${reg.biome_source === 'ecorregiao_resolve' ? ' · bioma aproximado pela ecorregião' : ''}</div>
          </div>
          ${badge}
        </div>
        ${r.land_use ? `<div class="section-title" style="margin-top:4px">Uso da terra desde 1985 · MapBiomas</div>${landUseStripHtml(r.land_use)}` : ''}
        ${socHistoryHtml(r.soc_history)}
      </div>`;
}

function inputsHtml(r) {
    const req = state.lastResult?.request || {};
    const src = r.data_sources || {};
    const tag = (manual) => `<span class="pill ${manual ? 'pill-warn' : 'pill-soft'}" style="margin-left:6px">${manual ? 'manual' : 'auto'}</span>`;
    const mu = r.management_used || {};
    return `
      <div>
        <div class="section-title">Parâmetros usados</div>
        <div class="inputs-list">
          <div><span>Cultura</span><strong>${escapeHtml(CROP_LABELS[r.crop_type_used] || r.crop_type_used || '–')}</strong></div>
          <div><span>Manejo atual</span><strong style="text-align:right">${escapeHtml(managementLabel(mu))}</strong></div>
          <div><span>Biomassa (palhada e raízes)</span><span><strong>${r.biomass_source === 'yield' ? 'Produtividade informada' : 'Satélite (NDVI)'}</strong>${tag(r.biomass_source === 'yield')}</span></div>
          ${r.biomass_source === 'yield' ? `<div><span>Produtividade</span><strong>${fmt(req.yield_main, 1)}${req.yield_second ? ' + ' + fmt(req.yield_second, 1) : ''} ${req.yield_unit === 't_ha' ? 't/ha' : 'sc/ha'}</strong></div>` : ''}
          <div><span>Estoque de C inicial</span><span><strong>${fmt(Number(r.soc_stock_initial_tC_ha), 1)} tC/ha</strong>${tag(req.soc_stock != null || !!src.soil_lab)}</span></div>
          ${src.soc_stock ? `<div><span>Fonte do solo</span><strong>${escapeHtml(SOIL_SOURCE_LABELS[src.soc_stock] || src.soc_stock)}</strong></div>` : ''}
          ${src.soil_lab && req.soil_lab ? `<div><span>Laudo de solo</span><strong style="text-align:right">${LAB_UNIT_LABELS[req.soil_lab.unit]} ${fmt(req.soil_lab.value, 2)} ${LAB_UNIT_SUFFIX[req.soil_lab.unit]} · 0–${fmt(src.soil_lab.depth_cm, 0)} cm${src.soil_lab.bulk_density ? ` · dens. ${fmt(src.soil_lab.bulk_density, 2)}${src.soil_lab.bulk_density_estimated ? ' (estimada)' : ''}` : ''}</strong></div>` : ''}
          <div><span>Argila (0–30 cm)</span><span><strong>${fmt(Number(r.clay_fraction_used) * 100, 1)}%</strong>${tag(req.clay_fraction != null)}</span></div>
          <div><span>Temperatura média</span><span><strong>${fmt(Number(r.temperature_used), 1)} °C</strong>${tag(req.temperature != null)}</span></div>
          <div><span>Precipitação anual</span><span><strong>${fmt(Number(r.precipitation_used), 0)} mm</strong>${tag(req.precipitation != null)}</span></div>
          <div><span>Clima (fatores IPCC)</span><strong>${escapeHtml(regimeLabel(r.region, mu))}</strong></div>
          ${src.ndvi ? `<div><span>Imagens de satélite</span><strong>${escapeHtml(NDVI_SOURCE_LABELS[src.ndvi] || src.ndvi)}${r.ndvi_metadata?.months_with_data ? ` · ${r.ndvi_metadata.months_with_data} meses` : ''}</strong></div>` : ''}
          <div><span>Período das imagens</span><strong>${escapeHtml(req.start_date || '')} → ${escapeHtml(req.end_date || '')}</strong></div>
          ${src.climate_period ? `<div><span>Clima (TerraClimate)</span><strong>${escapeHtml(src.climate_period.start)} → ${escapeHtml(src.climate_period.end)}</strong></div>` : ''}
        </div>
      </div>`;
}

function warningsHtml(warnings) {
    if (!Array.isArray(warnings) || !warnings.length) return '';
    return `
      <div class="notice notice-warn">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4M12 17h.01"/></svg>
        <ul>${warnings.map(w => `<li>${escapeHtml(w)}</li>`).join('')}</ul>
      </div>`;
}

const methodNote = `
  <div class="notice notice-info">
    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>
    <span>Modelo RothC-26.3 (mensal, 0–30 cm) calibrado para o Cerrado com experimentos de campo em Rio Verde/Montividiu-GO (Corbeels et al., 2016; erro de validação ~10%), fatores de manejo do IPCC 2019 por regime climático (tropical, subtropical e de altitude) e histórico de uso da terra do MapBiomas desde 1985. Bioma pelo IBGE; nos biomas ainda sem calibração própria, a margem de erro é ampliada. Estimativa indicativa: intervalos de 95% por Monte Carlo. Não substitui análise de solo para certificação.</span>
  </div>`;

function displayResults(data) {
    $('downloadBtn').classList.remove('hidden');

    if (data.analysis_mode === 'tiles') {
        displayTilesResults(data);
        return;
    }

    clearTiles();
    const u = data.uncertainty || {};
    openResults('Resultado · modo rápido');
    $('resultsBody').innerHTML = `
        ${heroHtml({
            delta: data.delta_soc_tC_ha,
            co2e: data.co2e_t_ha,
            area: data.area_hectares,
            uDelta: { co2e: u.co2e_t_ha },
            label: data.co2e_t_ha >= 0 ? 'Sequestro estimado · manejo atual' : 'Perda estimada de carbono · manejo atual'
        })}
        ${warningsHtml(data.warnings)}
        ${scenarioHtml(data, data.area_hectares)}
        ${regionHtml(data)}
        ${soilKpisHtml(data)}
        ${flowHtml(data, u)}
        ${sparklineHtml(data.ndvi_timeseries, data.ndvi_mean)}
        ${inputsHtml(data)}
        ${methodNote}`;
}

/* ---------- Modo tiles ---------- */

function colorScale(value, min, max) {
    if (typeof value !== 'number' || !isFinite(value)) return '#adb5bd';
    const t = max > min ? Math.max(0, Math.min(1, (value - min) / (max - min))) : 1;
    // vermelho (#d7301f) → amarelo (#f4c542) → verde (#2f9e44)
    const stops = [[215, 48, 31], [244, 197, 66], [47, 158, 68]];
    const seg = t < 0.5 ? 0 : 1;
    const lt = t < 0.5 ? t * 2 : (t - 0.5) * 2;
    const c = stops[seg].map((s, i) => Math.round(s + (stops[seg + 1][i] - s) * lt));
    return `rgb(${c.join(',')})`;
}

function displayTilesResults(data) {
    const summary = data.summary || {};
    const stats = data.tile_stats || {};
    const tiles = Array.isArray(data.tiles) ? data.tiles : [];
    const okVals = tiles.filter(t => t.status === 'ok').map(t => Number(t.result?.delta_soc_tC_ha)).filter(isFinite);
    const min = okVals.length ? Math.min(...okVals) : 0;
    const max = okVals.length ? Math.max(...okVals) : 1;

    renderTiles(tiles, min, max);

    openResults('Resultado · modo robusto');
    $('resultsBody').innerHTML = `
        ${heroHtml({
            delta: summary.delta_soc_tC_ha,
            co2e: summary.co2e_t_ha,
            area: data.area_hectares,
            label: 'Média dos tiles válidos'
        })}
        <div class="kpi-grid">
          <div class="kpi"><div class="kpi-label">Tiles válidos</div><div class="kpi-value">${stats.ok || 0}/${stats.total || 0}</div></div>
          <div class="kpi"><div class="kpi-label">Estoque de C médio</div><div class="kpi-value">${fmt(summary.soc_stock_initial_tC_ha, 1)} <small class="kpi-sub">tC/ha</small></div></div>
          <div class="kpi"><div class="kpi-label">ΔSOC mínimo</div><div class="kpi-value">${fmt(okVals.length ? min : null, 3)}</div></div>
          <div class="kpi"><div class="kpi-label">ΔSOC máximo</div><div class="kpi-value">${fmt(okVals.length ? max : null, 3)}</div></div>
        </div>
        ${warningsHtml(data.warnings)}
        ${okVals.length ? scenarioHtml(summary, data.area_hectares) : ''}
        ${okVals.length ? regionHtml(summary) : ''}
        ${okVals.length ? flowHtml(summary, null) : ''}
        <div>
          <div class="section-title">Tiles · clique para localizar no mapa</div>
          <div class="tile-table">
            ${tiles.map(t => tileRowHtml(t, min, max)).join('') || '<div class="tile-row">Nenhum tile.</div>'}
          </div>
        </div>
        ${methodNote}`;

    $('resultsBody').querySelectorAll('.tile-row[data-tile-id]').forEach(row => {
        row.addEventListener('click', () => {
            const id = row.dataset.tileId;
            selectTile(id);
            const rect = state.tileRectById[id];
            if (rect) { state.map.fitBounds(rect.getBounds(), { maxZoom: state.map.getZoom() }); rect.openPopup(); }
        });
    });
}

function tileRowHtml(t, min, max) {
    const id = escapeHtml(t.id);
    if (t.status !== 'ok') {
        return `
          <div class="tile-row error" data-tile-id="${id}">
            <span class="tile-id">#${id}</span>
            <span class="tile-err" title="${escapeHtml(t.error)}">${escapeHtml((t.error || 'erro').split('\n')[0])}</span>
            <span class="pill">erro</span>
          </div>`;
    }
    const r = t.result || {};
    return `
      <div class="tile-row" data-tile-id="${id}">
        <span class="tile-id"><span class="tile-swatch" style="background:${colorScale(r.delta_soc_tC_ha, min, max)}"></span>#${id}</span>
        <span class="muted small">Biomassa ${fmt(r.biomass_t_ha, 1)} t/ha · argila ${fmt(Number(r.clay_fraction_used) * 100, 0)}%</span>
        <span class="tile-val">${fmt(r.delta_soc_tC_ha, 3)}<small>${fmt(r.co2e_t_ha, 2)} tCO₂e</small></span>
      </div>`;
}

function renderTiles(tiles, min, max) {
    clearTiles();
    if (!tiles.length) return;

    const bounds = [];
    tiles.forEach(t => {
        const b = t.bbox;
        if (!b) return;
        const id = String(t.id);
        const ok = t.status === 'ok';
        const v = ok ? t.result?.delta_soc_tC_ha : null;
        const rect = L.rectangle([[b.min_lat, b.min_lon], [b.max_lat, b.max_lon]], {
            color: ok ? '#1b3a24' : '#868e96',
            weight: 1,
            fillColor: ok ? colorScale(v, min, max) : '#ced4da',
            fillOpacity: 0.55,
            dashArray: ok ? null : '3 3'
        });
        rect.bindPopup(ok
            ? `<strong>Tile #${escapeHtml(id)}</strong><br>ΔSOC: ${fmt(v, 3)} tC/ha<br>CO₂e: ${fmt(t.result?.co2e_t_ha, 2)} tCO₂e/ha`
            : `<strong>Tile #${escapeHtml(id)}</strong><br>${escapeHtml((t.error || 'Erro desconhecido').split('\n')[0])}`);
        rect.on('click', (e) => { L.DomEvent.stopPropagation(e); selectTile(id); });
        rect.addTo(state.tileLayerGroup);
        state.tileRectById[id] = rect;
        bounds.push([b.min_lat, b.min_lon], [b.max_lat, b.max_lon]);
    });

    $('legendMin').textContent = fmt(min, 3);
    $('legendMax').textContent = fmt(max, 3);
    $('mapLegend').classList.remove('hidden');
    if (bounds.length) {
        // deixa espaço para o painel de resultados (que fica sobre o mapa no desktop)
        const panelW = window.innerWidth > 820 ? $('results').offsetWidth + 28 : 0;
        state.map.fitBounds(bounds, { paddingTopLeft: [40, 60], paddingBottomRight: [panelW + 20, 40] });
    }
}

function selectTile(id) {
    state.selectedTileId = id;
    Object.entries(state.tileRectById).forEach(([tid, rect]) => {
        rect.setStyle(tid === id ? { weight: 3, color: '#000' } : { weight: 1, color: '#1b3a24' });
        if (tid === id) rect.bringToFront();
    });
    document.querySelectorAll('.tile-row').forEach(el => el.classList.toggle('selected', el.dataset.tileId === id));
    document.querySelector(`.tile-row[data-tile-id="${CSS.escape(id)}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

function showError(message) {
    openResults('Não foi possível calcular');
    $('downloadBtn').classList.add('hidden');
    $('resultsBody').innerHTML = `
      <div class="notice notice-error">
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M15 9l-6 6M9 9l6 6"/></svg>
        <span style="white-space:pre-wrap;word-break:break-word">${escapeHtml(message)}</span>
      </div>
      <p class="muted small">Dicas: tente um período maior (menos nuvens), uma área menor ou verifique as credenciais do Sentinel Hub / Earth Engine no servidor.</p>`;
}

async function downloadResult() {
    if (!state.lastResult) return;
    if (!window.CarbonReport || !window.jspdf) {
        toast('Não foi possível carregar o gerador de PDF. Verifique a conexão.', 'error');
        return;
    }
    const btn = $('downloadBtn');
    btn.disabled = true;
    btn.querySelector('span').textContent = 'Gerando…';
    try {
        const [lat, lon] = centroid(state.lastResult.request.coordinates.map(c => [c.lat, c.lon]));
        const place = await Promise.race([
            getLocationName(lat, lon),
            new Promise(r => setTimeout(() => r(null), 4000)),
        ]);
        await window.CarbonReport.build(state.lastResult, {
            locationName: place && !/^(Não foi|Localização não)/.test(place) ? place : null,
            cropLabels: CROP_LABELS,
            managementLabel,
        });
        toast('Relatório CarbonBalance.pdf gerado.');
    } catch (err) {
        console.error(err);
        toast('Erro ao gerar o PDF: ' + err.message, 'error');
    } finally {
        btn.disabled = false;
        btn.querySelector('span').textContent = 'Baixar PDF';
    }
}

function centroid(coords) {
    const n = coords.length || 1;
    return [coords.reduce((a, c) => a + c[0], 0) / n, coords.reduce((a, c) => a + c[1], 0) / n];
}

/* ---------- Busca de local ---------- */

const COORD_RE = /^\s*(-?\d{1,2}(?:[.,]\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:[.,]\d+)?)\s*$/;

function renderSearchResults(items) {
    const ul = $('mapSearchResults');
    if (!items) { ul.classList.add('hidden'); ul.innerHTML = ''; return; }
    ul.innerHTML = items.length
        ? items.map((it, i) => `<li role="option" data-i="${i}"><strong>${escapeHtml(it.title)}</strong><span>${escapeHtml(it.sub)}</span></li>`).join('')
        : '<li class="empty">Nenhum local encontrado</li>';
    ul.classList.remove('hidden');
    ul.querySelectorAll('li[data-i]').forEach(li => li.addEventListener('mousedown', (e) => {
        e.preventDefault();
        goToSearchResult(items[Number(li.dataset.i)]);
    }));
    state.searchItems = items;
}

function goToSearchResult(it) {
    if (it.bbox) state.map.fitBounds(it.bbox, { maxZoom: 15 });
    else state.map.setView([it.lat, it.lon], 15);
    $('mapSearchInput').value = it.title;
    renderSearchResults(null);
    $('mapSearchInput').blur();
}

async function searchPlaces(q) {
    const m = q.match(COORD_RE);
    if (m) {
        const lat = parseFloat(m[1].replace(',', '.')), lon = parseFloat(m[2].replace(',', '.'));
        if (Math.abs(lat) <= 90 && Math.abs(lon) <= 180) {
            return [{ title: `${lat.toFixed(5)}, ${lon.toFixed(5)}`, sub: 'Ir para coordenada', lat, lon }];
        }
    }
    const url = `https://nominatim.openstreetmap.org/search?format=json&limit=6&countrycodes=br&accept-language=pt-BR&q=${encodeURIComponent(q)}`;
    const res = await fetch(url);
    const data = await res.json();
    return data.map(d => {
        const parts = d.display_name.split(',').map(x => x.trim());
        const b = d.boundingbox && d.boundingbox.map(Number);
        return {
            title: parts[0],
            sub: parts.slice(1, 4).join(', '),
            lat: Number(d.lat), lon: Number(d.lon),
            bbox: b ? [[b[0], b[2]], [b[1], b[3]]] : null,
        };
    });
}

function bindSearch() {
    const input = $('mapSearchInput');
    let timer = null, seq = 0;
    const run = async (immediate) => {
        const q = input.value.trim();
        clearTimeout(timer);
        if (q.length < 3) { renderSearchResults(null); return; }
        const go = async () => {
            const my = ++seq;
            try {
                const items = await searchPlaces(q);
                if (my === seq && document.activeElement === input) renderSearchResults(items);
                return items;
            } catch { if (my === seq) renderSearchResults([]); return []; }
        };
        if (immediate) return go();
        timer = setTimeout(go, 500);   // respeita o limite de uso do Nominatim
    };
    input.addEventListener('input', () => run(false));
    input.addEventListener('focus', () => { if (state.searchItems && input.value.trim().length >= 3) renderSearchResults(state.searchItems); });
    input.addEventListener('blur', () => setTimeout(() => renderSearchResults(null), 150));
    input.addEventListener('keydown', (e) => { if (e.key === 'Escape') { renderSearchResults(null); input.blur(); } });
    $('mapSearch').addEventListener('submit', async (e) => {
        e.preventDefault();
        const items = (await run(true)) || state.searchItems || [];
        if (items.length) goToSearchResult(items[0]);
        else toast('Local não encontrado', 'error');
    });
}

/* ---------- Localização ---------- */

async function getLocationName(lat, lon) {
    try {
        const res = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lon}&zoom=10&addressdetails=1&accept-language=pt-BR`);
        const data = await res.json();
        const a = data.address || {};
        const parts = [a.city || a.town || a.village || a.municipality, a.state || a.region, a.country].filter(Boolean);
        return parts.length ? parts.join(', ') : (data.display_name || 'Localização não identificada');
    } catch {
        return 'Não foi possível identificar a localização';
    }
}

async function useCoordinates() {
    const lat = parseFloat($('latitude').value);
    const lon = parseFloat($('longitude').value);
    if (isNaN(lat) || isNaN(lon) || lat < -90 || lat > 90 || lon < -180 || lon > 180) {
        toast('Coordenadas inválidas. Latitude: −90 a 90 · Longitude: −180 a 180', 'error');
        return;
    }
    const d = 0.0007; // ~150 m de lado → ~2 ha
    state.coordinates = [[lat + d, lon - d], [lat + d, lon + d], [lat - d, lon + d], [lat - d, lon - d]];
    redrawShape();
    state.map.setView([lat, lon], 16);

    $('locationInfo').classList.remove('hidden');
    $('locationName').textContent = 'Identificando local…';
    $('locationName').textContent = await getLocationName(lat, lon);
}

function getMyLocation() {
    if (!navigator.geolocation) { toast('Geolocalização não suportada neste navegador', 'error'); return; }
    const btn = $('myLocationBtn');
    btn.disabled = true;

    navigator.geolocation.getCurrentPosition(async (pos) => {
        const { latitude: lat, longitude: lon } = pos.coords;
        state.map.setView([lat, lon], 16);
        if (state.myLocationMarker) state.map.removeLayer(state.myLocationMarker);
        state.myLocationMarker = L.marker([lat, lon], {
            interactive: true,
            icon: L.divIcon({ className: '', html: '<div class="my-location-dot"></div>', iconSize: [18, 18], iconAnchor: [9, 9] })
        }).addTo(state.map);
        btn.disabled = false;
        const name = await getLocationName(lat, lon);
        state.myLocationMarker.bindPopup(`<strong>Sua localização</strong><br>${escapeHtml(name)}`).openPopup();
    }, (err) => {
        const msgs = { 1: 'Permissão de localização negada', 2: 'Localização indisponível', 3: 'Tempo esgotado ao buscar localização' };
        toast(msgs[err.code] || 'Erro ao obter localização', 'error');
        btn.disabled = false;
    }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 });
}

/* ---------- Bootstrap ---------- */

function bindEvents() {
    $('carbonForm').addEventListener('submit', calculateCarbonBalance);
    $('undoBtn').addEventListener('click', undoVertex);
    $('clearBtn').addEventListener('click', clearArea);
    $('myLocationBtn').addEventListener('click', getMyLocation);
    $('mapLocateBtn').addEventListener('click', getMyLocation);
    $('fitAreaBtn').addEventListener('click', () => {
        if (state.shapeLayer) state.map.fitBounds(state.shapeLayer.getBounds(), { padding: [60, 60] });
    });
    bindSearch();
    $('useCoordinatesBtn').addEventListener('click', useCoordinates);
    $('closeResultsBtn').addEventListener('click', closeResults);
    $('downloadBtn').addEventListener('click', downloadResult);

    ['latitude', 'longitude'].forEach(id => $(id).addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); useCoordinates(); }
    }));

    ['startDate', 'endDate'].forEach(id => $(id).addEventListener('change', () => {
        document.querySelectorAll('.chip[data-months]').forEach(c => c.classList.remove('active'));
        validateForm();
    }));
    document.querySelectorAll('.chip[data-months]').forEach(c =>
        c.addEventListener('click', () => setPeriod(Number(c.dataset.months))));

    $('cropType').addEventListener('change', () => { updateManagementUI(); validateForm(); });
    ['scenarioToggle', 'scenarioYears'].forEach(id => $(id).addEventListener('input', updateManagementUI));
    document.querySelectorAll('input[name="analysisMode"]').forEach(el => el.addEventListener('change', updateModeUI));
    $('maxTiles').addEventListener('input', () => { $('maxTilesOut').textContent = $('maxTiles').value; });
    ['yieldMain', 'yieldSecond', 'labValue', 'labDepth', 'labDensity', 'clayPct'].forEach(id => $(id).addEventListener('input', () => {
        $(id).classList.remove('invalid');
        updateFarmerUI();
    }));
    $('labUnit').addEventListener('change', updateFarmerUI);
    document.querySelectorAll('.seg-btn[data-unit]').forEach(b => b.addEventListener('click', () => setYieldUnit(b.dataset.unit)));
    ['socStock', 'temperature', 'precipitation'].forEach(id => $(id).addEventListener('input', () => {
        $(id).classList.remove('invalid');
        updateAdvancedBadge();
    }));

    document.addEventListener('keydown', (e) => {
        const tag = document.activeElement?.tagName;
        if ((e.ctrlKey || e.metaKey) && e.key === 'z' && tag !== 'INPUT') { e.preventDefault(); undoVertex(); }
        if (e.key === 'Escape') closeResults();
    });
}

initMap();
bindEvents();
setPeriod(12);
updateModeUI();
setYieldUnit('sc_ha');
updateManagementUI();
updateAreaUI();
