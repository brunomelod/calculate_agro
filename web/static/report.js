'use strict';
/* =========================================================
   CarbonBalance — relatório em PDF (jsPDF)
   Gera "CarbonBalance.pdf" com tudo o que foi consultado:
   identificação e croqui da área, resultado, cenário,
   balanço detalhado, NDVI, parâmetros, avisos e metodologia.
   ========================================================= */
(function () {
    const C = {
        green900: [15, 61, 28], green700: [27, 107, 47], green600: [35, 133, 58], green500: [47, 158, 68],
        green50: [238, 247, 238], blue: [28, 109, 208], blue50: [240, 246, 254], red: [190, 50, 30], red50: [253, 238, 234],
        amber: [150, 100, 20], amber50: [255, 248, 230],
        text: [23, 34, 26], text2: [76, 90, 79], text3: [124, 136, 126], line: [222, 228, 220], soft: [246, 249, 245], white: [255, 255, 255],
    };
    const PAGE_W = 210, PAGE_H = 297, M = 16, CONTENT_W = PAGE_W - 2 * M;
    const TOP = 26, BOTTOM = PAGE_H - 18;

    // Fontes padrão do PDF usam WinAnsi: troca símbolos fora dela
    const t = (s) => String(s ?? '')
        .replace(/₂/g, '2').replace(/Δ/g, 'Variação ').replace(/→/g, '->').replace(/≈/g, '~')
        .replace(/[  ]/g, ' ').replace(/ /g, ' ');
    const nf = (d) => new Intl.NumberFormat('pt-BR', { minimumFractionDigits: d, maximumFractionDigits: d });
    const f = (v, d = 2) => (typeof v === 'number' && isFinite(v)) ? nf(d).format(v) : '–';
    const sign = (v, d = 2) => (typeof v === 'number' && isFinite(v) && v > 0 ? '+' : '') + f(v, d);
    const fArea = (ha) => !ha ? '–' : ha < 1 ? `${f(ha * 10000, 0)} m²` : ha < 100 ? `${f(ha, 2)} ha` : `${f(ha, 0)} ha`;
    const ci = (u, d = 2) => u ? `IC 95%: ${f(u.ci_95_lower, d)} a ${f(u.ci_95_upper, d)}` : '';
    const ciShort = (u, d = 2) => u ? `${f(u.ci_95_lower, d)} a ${f(u.ci_95_upper, d)}` : '';
    const TILLAGE = { conventional: 'Preparo convencional', reduced: 'Cultivo mínimo', no_till: 'Plantio direto' };
    const LAB_UNIT = { mo_pct: 'MO (%)', mo_g_dm3: 'MO (g/dm³)', c_pct: 'C orgânico (%)', c_g_kg: 'C orgânico (g/kg)' };

    function build(last, opts = {}) {
        const { jsPDF } = window.jspdf;
        const doc = new jsPDF({ unit: 'mm', format: 'a4', compress: true });
        const req = last.request || {};
        const res = last.response || {};
        const tiles = res.analysis_mode === 'tiles';
        // no modo por zonas, os metadados (fontes, argila, clima, NDVI) estão em cada zona
        const okTiles = tiles ? (res.tiles || []).filter(tl => tl.status === 'ok').map(tl => tl.result || {}) : [];
        const avg = (k) => okTiles.length ? okTiles.reduce((a, r) => a + (Number(r[k]) || 0), 0) / okTiles.length : undefined;
        const META = tiles ? {
            ...(okTiles[0] || {}),
            clay_fraction_used: avg('clay_fraction_used'),
            temperature_used: avg('temperature_used'),
            precipitation_used: avg('precipitation_used'),
            ndvi_mean: avg('ndvi_mean'),
            soc_stock_initial_tC_ha: avg('soc_stock_initial_tC_ha'),
        } : res;
        const R = tiles ? {
            ...(res.summary || {}),
            area_hectares: res.area_hectares,
            warnings: res.warnings,
            biomass_source: META.biomass_source,
            calibration: META.calibration,
            input_breakdown: okTiles.length ? Object.fromEntries(['residue_tC_ha', 'root_tC_ha', 'rhizodeposition_tC_ha']
                .map(k => [k, okTiles.reduce((a, r) => a + (r.input_breakdown?.[k] || 0), 0) / okTiles.length])) : undefined,
        } : res;
        const u = R.uncertainty || {};
        const at = new Date(last.at || Date.now());
        const code = `CB-${at.toISOString().slice(0, 10).replace(/-/g, '')}-${String(at.getHours()).padStart(2, '0')}${String(at.getMinutes()).padStart(2, '0')}`;
        const dateStr = at.toLocaleDateString('pt-BR');
        const timeStr = at.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
        const coords = (req.coordinates || []).map(c => [c.lat, c.lon]);
        const center = coords.length ? [coords.reduce((a, c) => a + c[0], 0) / coords.length, coords.reduce((a, c) => a + c[1], 0) / coords.length] : null;
        const cropLabel = (opts.cropLabels || {})[req.crop_type] || req.crop_type || '–';
        const mgmtLabel = opts.managementLabel || ((m) => m ? TILLAGE[m.tillage] || m.tillage : '–');
        const src = META.data_sources || {};
        const REG = R.region || META.region || null;
        const LU = R.land_use || META.land_use || null;
        const SOCH = R.soc_history || META.soc_history || null;
        const regimeTxt = REG ? `${REG.temperature_regime_label || 'Tropical'} ${REG.moisture_regime === 'dry' ? 'seco' : 'úmido'}`
            : ((R.management_used || {}).climate_zone === 'dry' ? 'Tropical seco' : 'Tropical úmido');
        const SOIL_SRC = { mapbiomas_solo: 'MapBiomas Solo (30 m)', soilgrids_250m: 'SoilGrids 250 m (ISRIC)',
            'mapbiomas_solo+soilgrids': 'MapBiomas Solo + SoilGrids', lab: 'Laudo de solo', manual: 'Informado pelo usuário', default: 'Valor padrão' };
        const soilSrcTxt = SOIL_SRC[src.soc_stock] || 'SoilGrids 250 m (ISRIC)';
        const claySrcTxt = SOIL_SRC[src.soil] || 'SoilGrids 250 m (ISRIC)';
        const ndviSrcTxt = { sentinel2: 'Sentinel-2', 'sentinel2+landsat': 'Sentinel-2 + Landsat 8/9', landsat: 'Landsat 8/9' }[src.ndvi] || 'Sentinel-2';
        const LU_RGB = { native_forest: [31, 111, 63], native_open: [141, 180, 90], pasture: [230, 195, 92], annual: [217, 140, 63],
            perennial: [160, 82, 45], plantation: [107, 79, 158], other: [173, 181, 189] };

        let y = 0;

        /* ---------- primitivas ---------- */
        const fill = (c) => doc.setFillColor(...c);
        const stroke = (c) => doc.setDrawColor(...c);
        const color = (c) => doc.setTextColor(...c);
        const font = (bold, size) => { doc.setFont('helvetica', bold ? 'bold' : 'normal'); doc.setFontSize(size); };

        function text(str, x, yy, o = {}) {
            font(o.bold, o.size || 9.5);
            color(o.color || C.text);
            const lines = o.maxWidth ? doc.splitTextToSize(t(str), o.maxWidth) : [t(str)];
            doc.text(lines, x, yy, { align: o.align || 'left', baseline: o.baseline || 'alphabetic', lineHeightFactor: o.lh || 1.35 });
            return lines.length * (o.size || 9.5) * 0.3528 * (o.lh || 1.35);
        }

        function newPage() {
            doc.addPage();
            pageHeader();
            y = TOP + 4;
        }
        function ensure(h) { if (y + h > BOTTOM) newPage(); }

        function pageHeader() {
            fill(C.green900); doc.rect(0, 0, PAGE_W, 14, 'F');
            logo(M, 3.5, 7);
            text('CarbonBalance', M + 9.5, 9, { bold: true, size: 11, color: C.white });
            text('Relatório de carbono no solo', M + 39, 9, { size: 8.5, color: [190, 225, 200] });
            text(`${code} · ${dateStr}`, PAGE_W - M, 9, { size: 8, color: [190, 225, 200], align: 'right' });
        }

        function logo(x, yy, s) {
            fill(C.green500); doc.roundedRect(x, yy, s, s, 1.6, 1.6, 'F');
            // folha estilizada
            fill(C.white);
            doc.ellipse(x + s * 0.52, yy + s * 0.46, s * 0.26, s * 0.17, 'F');
            stroke(C.green500); doc.setLineWidth(0.35);
            doc.line(x + s * 0.3, yy + s * 0.72, x + s * 0.72, yy + s * 0.3);
        }

        // keep: espaço mínimo do conteúdo que vem logo abaixo (evita título órfão no fim da página)
        function sectionTitle(n, title, sub, keep = 30) {
            ensure(18 + (sub ? 5 : 0) + keep);
            y += 4;
            fill(C.green600); doc.roundedRect(M, y - 4.2, 6, 6, 1.2, 1.2, 'F');
            text(String(n), M + 3, y - 0.1, { bold: true, size: 9, color: C.white, align: 'center' });
            text(title, M + 9, y, { bold: true, size: 13, color: C.green900 });
            y += 3;
            if (sub) { y += text(sub, M + 9, y + 1.5, { size: 8.5, color: C.text3, maxWidth: CONTENT_W - 9 }); }
            stroke(C.line); doc.setLineWidth(0.3); doc.line(M, y + 1, PAGE_W - M, y + 1);
            y += 6;
        }

        function kvRows(rows, x, w, labelW) {
            rows.forEach(([k, v], i) => {
                const lines = doc.splitTextToSize(t(v), w - labelW - 3);
                const h = Math.max(6.4, lines.length * 4.1 + 2.4);
                if (i % 2 === 0) { fill(C.soft); doc.rect(x, y, w, h, 'F'); }
                text(k, x + 2.5, y + 4.3, { size: 8.5, color: C.text2 });
                font(true, 8.8); color(C.text); doc.text(lines, x + labelW, y + 4.3);
                y += h;
            });
        }

        function table(head, rows, widths, o = {}) {
            const rowH = o.rowH || 6.6;
            const drawHead = () => {
                fill(C.green900); doc.rect(M, y, CONTENT_W, rowH, 'F');
                let x = M;
                head.forEach((h, i) => {
                    const al = (o.leftCols || [0]).includes(i) ? 'left' : 'right';
                    text(h, al === 'left' ? x + 2.5 : x + widths[i] - 2.5, y + 4.4, { bold: true, size: 8, color: C.white, align: al });
                    x += widths[i];
                });
                y += rowH;
            };
            ensure(rowH * 2);
            drawHead();
            rows.forEach((r, ri) => {
                if (y + rowH > BOTTOM) { newPage(); drawHead(); }
                if (r.highlight) { fill(C.green50); doc.rect(M, y, CONTENT_W, rowH, 'F'); }
                else if (ri % 2 === 1) { fill(C.soft); doc.rect(M, y, CONTENT_W, rowH, 'F'); }
                let x = M;
                r.cells.forEach((cell, i) => {
                    const al = (o.leftCols || [0]).includes(i) ? 'left' : 'right';
                    text(cell, al === 'left' ? x + 2.5 + (r.indent ? 4 : 0) : x + widths[i] - 2.5, y + 4.4,
                        { size: 8.4, bold: r.bold && (i === 0 || i === 1), color: r.muted ? C.text3 : C.text, align: al });
                    x += widths[i];
                });
                y += rowH;
            });
            stroke(C.line); doc.setLineWidth(0.3); doc.line(M, y, PAGE_W - M, y);
            y += 4;
        }

        function kpiCard(x, yy, w, h, label, value, unit, sub, tone) {
            const bg = tone === 'neg' ? C.red50 : tone === 'blue' ? C.blue50 : tone === 'pos' ? C.green50 : C.soft;
            const fg = tone === 'neg' ? C.red : tone === 'blue' ? C.blue : tone === 'pos' ? C.green700 : C.text;
            fill(bg); doc.roundedRect(x, yy, w, h, 2.5, 2.5, 'F');
            text(label, x + 4, yy + 6.5, { size: 7.8, color: C.text2, maxWidth: w - 8 });
            text(value, x + 4, yy + 16.5, { bold: true, size: 17, color: fg });
            font(true, 17); const vw = doc.getTextWidth(t(value));
            text(unit, x + 5 + vw, yy + 16.5, { size: 7.8, color: C.text2 });
            if (sub) text(sub, x + 4, yy + h - 4, { size: 7, color: C.text3, maxWidth: w - 8 });
        }

        function lineChart(x, yy, w, h, series, xLabels, yLabel) {
            const all = series.flatMap(s => s.values).filter(v => isFinite(v));
            if (all.length < 2) return;
            let mn = Math.min(...all), mx = Math.max(...all);
            const pad = (mx - mn) * 0.12 || 1; mn -= pad; mx += pad;
            const L = 14, B = 8, T = 3;
            const n = Math.max(...series.map(s => s.values.length));
            const px = (i) => x + L + i * (w - L - 3) / (n - 1);
            const py = (v) => yy + T + (mx - v) / (mx - mn) * (h - T - B);
            stroke(C.line); doc.setLineWidth(0.2);
            for (let k = 0; k <= 3; k++) {
                const v = mn + pad + k * ((mx - pad) - (mn + pad)) / 3;
                doc.line(x + L, py(v), x + w - 3, py(v));
                text(f(v, Math.abs(mx - mn) < 3 ? 2 : 0), x + L - 2, py(v) + 1.2, { size: 6.8, color: C.text3, align: 'right' });
            }
            if (yLabel) text(yLabel, x, yy + T - 0.5, { size: 6.8, color: C.text3 });
            series.forEach(s => {
                const pts = s.values.map((v, i) => [px(i), py(v)]);
                stroke(s.color); doc.setLineWidth(s.width || 0.7);
                if (s.dash) doc.setLineDashPattern([1.6, 1.2], 0);
                for (let i = 1; i < pts.length; i++) doc.line(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]);
                doc.setLineDashPattern([], 0);
                if (s.dots) { fill(s.color); pts.forEach(p => doc.circle(p[0], p[1], 0.6, 'F')); }
            });
            (xLabels || []).forEach(([i, lab]) => text(lab, px(i), yy + h - 1.5, { size: 6.8, color: C.text3, align: i === 0 ? 'left' : i >= n - 1 ? 'right' : 'center' }));
        }

        function sketch(x, yy, w, h) {
            fill(C.soft); stroke(C.line); doc.setLineWidth(0.3); doc.roundedRect(x, yy, w, h, 2.5, 2.5, 'FD');
            text('Croqui da área', x + 3.5, yy + 5.5, { bold: true, size: 8, color: C.text2 });
            if (coords.length < 3) return;
            const lat0 = center[0], cos0 = Math.cos(lat0 * Math.PI / 180);
            const pts = coords.map(([la, lo]) => [(lo - center[1]) * cos0 * 111320, (la - center[0]) * 110540]);
            const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
            const bw = Math.max(...xs) - Math.min(...xs), bh = Math.max(...ys) - Math.min(...ys);
            const boxX = x + 8, boxY = yy + 10, boxW = w - 16, boxH = h - 22;
            const sc = Math.min(boxW / (bw || 1), boxH / (bh || 1)) * 0.92;
            const cx = boxX + boxW / 2, cy = boxY + boxH / 2;
            const mx = (Math.max(...xs) + Math.min(...xs)) / 2, my = (Math.max(...ys) + Math.min(...ys)) / 2;
            const P = pts.map(([px, py]) => [cx + (px - mx) * sc, cy - (py - my) * sc]);
            // grade
            stroke([232, 237, 230]); doc.setLineWidth(0.15);
            for (let gx = boxX; gx <= boxX + boxW + 0.1; gx += boxW / 4) doc.line(gx, boxY, gx, boxY + boxH);
            for (let gy = boxY; gy <= boxY + boxH + 0.1; gy += boxH / 4) doc.line(boxX, gy, boxX + boxW, gy);
            // polígono
            const segs = P.slice(1).map((p, i) => [p[0] - P[i][0], p[1] - P[i][1]]);
            fill([214, 236, 218]); stroke(C.green600); doc.setLineWidth(0.6);
            doc.lines(segs, P[0][0], P[0][1], [1, 1], 'FD', true);
            fill(C.green600); P.forEach(p => doc.circle(p[0], p[1], 0.8, 'F'));
            // norte
            const nx = x + w - 8, ny = yy + 9;
            fill(C.text2); doc.triangle(nx, ny, nx - 1.6, ny + 4, nx + 1.6, ny + 4, 'F');
            text('N', nx, ny + 7.6, { bold: true, size: 7, color: C.text2, align: 'center' });
            // dimensões
            const dim = (m) => m >= 1000 ? `${f(m / 1000, 2)} km` : `${f(m, 0)} m`;
            text(`${dim(bw)} × ${dim(bh)} · ${coords.length} vértices`, x + w / 2, yy + h - 4, { size: 7, color: C.text3, align: 'center' });
        }

        function paragraph(str, o = {}) {
            font(false, o.size || 9);
            const lines = doc.splitTextToSize(t(str), o.width || CONTENT_W);
            const lh = (o.size || 9) * 0.3528 * 1.45;
            if (lines.length * lh < 40) ensure(lines.length * lh);   // não quebra parágrafos curtos entre páginas
            lines.forEach(line => { ensure(lh); text(line, o.x || M, y + lh * 0.8, { size: o.size || 9, color: o.color || C.text2, bold: o.bold }); y += lh; });
            y += o.after ?? 2.5;
        }

        function callout(str, tone) {
            const bg = tone === 'warn' ? C.amber50 : tone === 'blue' ? C.blue50 : C.green50;
            const fg = tone === 'warn' ? C.amber : tone === 'blue' ? C.blue : C.green700;
            font(false, 8.8);
            const lines = doc.splitTextToSize(t(str), CONTENT_W - 10);
            const h = lines.length * 4.4 + 5;
            ensure(h + 2);
            fill(bg); doc.roundedRect(M, y, CONTENT_W, h, 2, 2, 'F');
            fill(fg); doc.rect(M, y, 1.2, h, 'F');
            color(C.text); doc.text(lines, M + 5, y + 5.4, { lineHeightFactor: 1.4 });
            y += h + 3;
        }

        /* =================== PÁGINA 1 =================== */
        // capa
        fill(C.green900); doc.rect(0, 0, PAGE_W, 66, 'F');
        fill([20, 80, 38]); doc.circle(PAGE_W - 12, 6, 42, 'F');
        fill([24, 95, 45]); doc.circle(PAGE_W - 4, -2, 24, 'F');
        logo(M, 13, 11);
        text('CarbonBalance', M + 14, 20.6, { bold: true, size: 16, color: C.white });
        text('Diagnóstico de carbono no solo', M + 14, 25.4, { size: 8.5, color: [190, 225, 200] });
        text('Relatório de Balanço de', M, 40, { bold: true, size: 21, color: C.white });
        text('Carbono no Solo', M, 49, { bold: true, size: 21, color: [134, 239, 172] });
        const subtitle = [opts.locationName, `${fArea(R.area_hectares)} · ${cropLabel}`].filter(Boolean).join('  ·  ');
        text(subtitle, M, 57.5, { size: 9.5, color: [210, 235, 215], maxWidth: 125 });
        // selo
        fill(C.white); doc.roundedRect(PAGE_W - M - 46, 36, 46, 22, 2.5, 2.5, 'F');
        text('CÓDIGO DO RELATÓRIO', PAGE_W - M - 43, 42, { size: 6.3, bold: true, color: C.text3 });
        text(code, PAGE_W - M - 43, 47.6, { size: 9.5, bold: true, color: C.green900 });
        text(`${dateStr} · ${timeStr}`, PAGE_W - M - 43, 53.2, { size: 7.8, color: C.text2 });
        y = 76;

        // 1. identificação
        sectionTitle(1, 'Identificação da área');
        const idTop = y;
        const idRows = [
            ['Localização', opts.locationName || 'Não identificada'],
            ['Coordenadas (centro)', center ? `${center[0].toFixed(5)}, ${center[1].toFixed(5)}` : '–'],
            ['Área', fArea(R.area_hectares)],
            ['Cultura / sistema', cropLabel],
            ...(REG ? [['Bioma / clima', `${REG.biome_label || '–'} · ${regimeTxt}`]] : []),
            ['Período analisado', `${fmtDate(req.start_date)} a ${fmtDate(req.end_date)}`],
            ['Manejo atual', mgmtLabel(req.management || R.management_used)],
            ['Modo de análise', tiles ? `Robusto · ${res.tile_stats?.ok ?? 0} zonas válidas` : 'Rápido · centro da área'],
        ];
        kvRows(idRows, M, 110, 40);
        const idBottom = y;
        sketch(M + 114, idTop, CONTENT_W - 114, Math.max(idBottom - idTop, 48));
        y = Math.max(idBottom, idTop + 48) + 6;

        // 2. resultado principal
        const delta = R.delta_soc_tC_ha, co2e = R.co2e_t_ha, area = R.area_hectares;
        const total = (typeof co2e === 'number' && typeof area === 'number') ? co2e * area : null;
        const gain = typeof co2e === 'number' && co2e >= 0;
        sectionTitle(2, 'Resultado com o manejo atual', 'Balanço anual de carbono no solo (camada 0–30 cm). Valores positivos indicam acúmulo de carbono; negativos, perda.', 36);
        ensure(34);
        const cw = (CONTENT_W - 9) / 4;
        kpiCard(M, y, cw, 30, gain ? 'Sequestro de carbono' : 'Emissão líquida', sign(co2e), 'tCO2e/ha/ano', ci(u.co2e_t_ha), gain ? 'pos' : 'neg');
        kpiCard(M + (cw + 3), y, cw, 30, 'Variação do estoque', sign(delta, 3), 'tC/ha/ano', ci(u.delta_soc_tC_ha, 2));
        kpiCard(M + 2 * (cw + 3), y, cw, 30, 'Total na área', sign(total, Math.abs(total) < 100 ? 1 : 0), 'tCO2e/ano', `${fArea(area)}`);
        kpiCard(M + 3 * (cw + 3), y, cw, 30, 'Estoque de C atual', f(R.soc_stock_initial_tC_ha, 1), 'tC/ha', src.soc_stock === 'manual' ? 'Informado pelo usuário' : `Fonte: ${soilSrcTxt.replace(' (30 m)', '').replace(' 250 m (ISRIC)', '')}`);
        y += 36;

        const ciTxt = u.co2e_t_ha ? ` O intervalo de confiança de 95% vai de ${f(u.co2e_t_ha.ci_95_lower)} a ${f(u.co2e_t_ha.ci_95_upper)} tCO2e/ha/ano.` : '';
        callout(
            `Com o manejo atual (${mgmtLabel(req.management || R.management_used)}), o solo desta área tende a ${gain ? 'acumular' : 'perder'} ` +
            `${f(Math.abs(delta), 2)} tC/ha por ano, o equivalente a ${f(Math.abs(co2e), 2)} tCO2e/ha/ano` +
            (total !== null ? ` (cerca de ${f(Math.abs(total), Math.abs(total) < 100 ? 1 : 0)} tCO2e por ano na área toda).` : '.') + ciTxt,
            gain ? 'green' : 'warn'
        );

        /* =================== CENÁRIO =================== */
        const sc = R.scenario;
        const traj = R.trajectory;
        if (sc) {
            sectionTitle(3, 'Cenário de mudança de manejo', `Projeção de ${sc.years} anos a partir do mesmo estado inicial do solo.`, 38);
            ensure(40);
            const cw3 = (CONTENT_W - 6) / 3;
            const scTotalArea = typeof sc.additional_tCO2e_ha === 'number' && typeof area === 'number' ? sc.additional_tCO2e_ha * area : null;
            kpiCard(M, y, cw3, 30, 'Carbono adicional por ano', sign(sc.additional_tCO2e_ha_yr), 'tCO2e/ha/ano', ci(u.scenario_additional_tCO2e_ha_yr), 'blue');
            kpiCard(M + cw3 + 3, y, cw3, 30, `Total em ${sc.years} anos`, sign(sc.additional_tCO2e_ha, 1), 'tCO2e/ha', `${f(sc.additional_tC_ha, 2)} tC/ha no solo`, 'blue');
            kpiCard(M + 2 * (cw3 + 3), y, cw3, 30, `Na área toda (${sc.years} anos)`, sign(scTotalArea, 0), 'tCO2e', fArea(area), 'blue');
            y += 36;
            table(['Prática', 'Manejo atual', 'Cenário'], [
                { cells: ['Preparo do solo', TILLAGE[(R.management_used || {}).tillage] || '–', TILLAGE[sc.management.tillage] || '–'] },
                { cells: ['Plantas de cobertura', yesNo((R.management_used || {}).cover_crop), yesNo(sc.management.cover_crop)] },
                { cells: ['Adubação orgânica', yesNo((R.management_used || {}).organic_amendment), yesNo(sc.management.organic_amendment)] },
            ], [CONTENT_W - 100, 50, 50]);
        }
        if (traj && (traj.baseline_tC_ha || []).length > 1) {
            ensure(70);
            text('Projeção do estoque de carbono no solo (tC/ha, 0–30 cm)', M, y + 2, { bold: true, size: 9.5 });
            y += 5;
            const yrs = traj.years || traj.baseline_tC_ha.map((_, i) => i);
            const series = [{ values: traj.baseline_tC_ha, color: C.text3, dash: !!traj.scenario_tC_ha, width: 0.7 }];
            if (traj.scenario_tC_ha) series.push({ values: traj.scenario_tC_ha, color: C.blue, width: 0.9 });
            fill(C.white); stroke(C.line); doc.roundedRect(M, y, CONTENT_W, 52, 2, 2, 'D');
            lineChart(M + 3, y + 3, CONTENT_W - 6, 46, series, [[0, 'Hoje'], [Math.floor((yrs.length - 1) / 2), `${yrs[Math.floor((yrs.length - 1) / 2)]} anos`], [yrs.length - 1, `${yrs[yrs.length - 1]} anos`]], 'tC/ha');
            y += 55;
            // legenda
            stroke(C.text3); doc.setLineWidth(0.7); if (traj.scenario_tC_ha) doc.setLineDashPattern([1.6, 1.2], 0);
            doc.line(M, y, M + 8, y); doc.setLineDashPattern([], 0);
            text(`Manejo atual: ${mgmtLabel(R.management_used)}`, M + 10, y + 1.2, { size: 8, color: C.text2 });
            if (traj.scenario_tC_ha) {
                stroke(C.blue); doc.setLineWidth(0.9); doc.line(M + 95, y, M + 103, y);
                text(`Cenário: ${mgmtLabel(sc.management)}`, M + 105, y + 1.2, { size: 8, color: C.text2 });
            }
            y += 7;
        }

        /* =================== BALANÇO DETALHADO =================== */
        let sec = sc ? 4 : 3;
        sectionTitle(sec++, 'Balanço de carbono detalhado (1º ano)', 'Entradas de carbono pela palhada, raízes e exsudatos, menos o CO2 liberado pela decomposição.');
        const bd = R.input_breakdown || {};
        const biomassSrc = R.biomass_source === 'yield' ? 'Produtividade' : 'Satélite (NDVI)';
        const rows = [
            { cells: ['Biomassa aérea', `${f(R.biomass_t_ha, 2)} t MS/ha`, ciShort(u.biomass_t_ha), biomassSrc] },
            { cells: ['Entrada total de carbono no solo', `${f(R.carbon_input_tC_ha, 2)} tC/ha`, ciShort(u.carbon_input_tC_ha), ''], bold: true },
        ];
        if (bd.residue_tC_ha !== undefined) {
            rows.push({ cells: ['Palhada (parte aérea)', `${f(bd.residue_tC_ha, 2)} tC/ha`, '', ''], indent: true, muted: true });
            rows.push({ cells: ['Raízes', `${f(bd.root_tC_ha, 2)} tC/ha`, '', ''], indent: true, muted: true });
            rows.push({ cells: ['Exsudatos radiculares', `${f(bd.rhizodeposition_tC_ha, 2)} tC/ha`, '', ''], indent: true, muted: true });
        }
        rows.push({ cells: ['Respiração do solo (CO2 liberado)', `${f(R.carbon_loss_tC_ha, 2)} tC/ha`, ciShort(u.carbon_loss_tC_ha), ''] });
        rows.push({ cells: ['Balanço líquido', `${sign(delta, 3)} tC/ha`, ciShort(u.delta_soc_tC_ha, 2), `${sign(co2e)} tCO2e/ha`], bold: true, highlight: true });
        table(['Componente', 'Valor', 'Incerteza (IC 95%)', 'Observação'], rows, [62, 32, 50, CONTENT_W - 144]);

        /* =================== REGIÃO E HISTÓRICO =================== */
        if (REG) {
            sectionTitle(sec++, 'Região e histórico da área', 'Bioma oficial (IBGE), regime climático do IPCC e uso da terra ano a ano (MapBiomas), que definem como o solo chegou ao estado atual.', 50);
            const calTxt = REG.calibration_status === 'calibrated'
                ? 'Calibrado com experimentos de longa duração no bioma'
                : 'Sem calibração própria: usa a do Cerrado, com margem de erro ampliada';
            kvRows([
                ['Bioma', `${REG.biome_label || 'Não identificado'}${REG.biome_source === 'ecorregiao_resolve' ? ' (aproximado pela ecorregião)' : ' (IBGE)'}`],
                ['Regime climático (IPCC)', regimeTxt + (REG.elevation_m != null ? ` · ${f(REG.elevation_m, 0)} m de altitude` : '')],
                ['Calibração do modelo', calTxt],
            ], M, CONTENT_W, 48);
            y += 2;
            if (LU && Array.isArray(LU.segments) && LU.segments.length) {
                ensure(34);
                text(`Uso da terra ${LU.years[0]}–${LU.years[LU.years.length - 1]} (MapBiomas Coleção 11)`, M, y + 3, { bold: true, size: 8.5 });
                y += 6;
                const y0 = LU.years[0], span = LU.years[LU.years.length - 1] - y0 + 1;
                LU.segments.forEach(sg => {
                    const x0 = M + (sg.start - y0) / span * CONTENT_W;
                    const w = (sg.end - sg.start + 1) / span * CONTENT_W;
                    fill(LU_RGB[sg.group] || LU_RGB.other); doc.rect(x0, y, w, 6, 'F');
                });
                text(String(y0), M, y + 10, { size: 7, color: C.text3 });
                text(String(LU.years[LU.years.length - 1]), M + CONTENT_W, y + 10, { size: 7, color: C.text3, align: 'right' });
                y += 13;
                table(['Período', 'Uso da terra', 'Anos'],
                    LU.segments.map(sg => ({ cells: [`${sg.start}–${sg.end}`, sg.label, String(sg.end - sg.start + 1)] })),
                    [34, CONTENT_W - 60, 26], { rowH: 6, leftCols: [0, 1] });
                if (LU.conversion_year) {
                    callout(`A vegetação nativa foi convertida em ${LU.conversion_year}. ${LU.recent_conversion
                        ? 'Como a abertura tem menos de 20 anos, o solo ainda pode estar perdendo o carbono herdado da vegetação; o modelo simula esse histórico.'
                        : 'A abertura tem mais de 20 anos; o solo está mais próximo do equilíbrio com o uso atual.'}`, LU.recent_conversion ? 'warn' : 'blue');
                }
            }
            if (SOCH && typeof SOCH.slope_last_years_tC_ha_yr === 'number') {
                paragraph(`Estoque de carbono mapeado pelo MapBiomas Solo (${SOCH.years[0]}–${SOCH.years[SOCH.years.length - 1]}): ${f(SOCH.values_tC_ha[SOCH.values_tC_ha.length - 1], 1)} tC/ha no último ano; tendência de ${sign(SOCH.slope_last_years_tC_ha_yr, 2)} tC/ha/ano nos últimos ${SOCH.window_years} anos (referência independente do modelo).`, { size: 8.5, color: C.text2 });
            }
            y += 4;
        }

        /* =================== ZONAS (modo robusto) =================== */
        if (tiles && Array.isArray(res.tiles)) {
            sectionTitle(sec++, 'Resultado por zona', `A área foi dividida em ${res.tile_stats?.total ?? res.tiles.length} zonas; ${res.tile_stats?.ok ?? 0} tiveram dados válidos.`);
            table(['Zona', 'Variação de estoque', 'CO2e', 'Biomassa', 'Situação'],
                res.tiles.map(tl => tl.status === 'ok'
                    ? { cells: [`#${tl.id}`, `${sign(tl.result?.delta_soc_tC_ha, 3)} tC/ha`, `${sign(tl.result?.co2e_t_ha)} tCO2e/ha`, `${f(tl.result?.biomass_t_ha, 1)} t/ha`, 'ok'] }
                    : { cells: [`#${tl.id}`, '–', '–', '–', 'sem dados'], muted: true }),
                [26, 42, 42, 36, CONTENT_W - 146], { rowH: 6 });
        }

        /* =================== NDVI =================== */
        const ts = META.ndvi_timeseries;
        if (ts && (ts.values || []).length > 2) {
            sectionTitle(sec++, `Vegetação no período (NDVI ${ndviSrcTxt})`, `Média da área a cada 10 dias, sem nuvens${src.ndvi === 'sentinel2+landsat' ? '; meses nublados completados com Landsat' : ''}. Indica o vigor da lavoura ao longo do ano.`, 58);
            ensure(56);
            fill(C.white); stroke(C.line); doc.roundedRect(M, y, CONTENT_W, 46, 2, 2, 'D');
            const d = ts.dates || [];
            lineChart(M + 3, y + 3, CONTENT_W - 6, 40, [{ values: ts.values.map(Number), color: C.green600, width: 0.8, dots: true }],
                [[0, fmtDate(d[0])], [ts.values.length - 1, fmtDate(d[d.length - 1])]], 'NDVI');
            y += 49;
            const vals = ts.values.map(Number);
            text(`Média ${f(META.ndvi_mean ?? vals.reduce((a, b) => a + b, 0) / vals.length, 3)}  ·  Mínimo ${f(Math.min(...vals), 2)}  ·  Máximo ${f(Math.max(...vals), 2)}  ·  ${vals.length} observações sem nuvem`,
                M, y + 2, { size: 8, color: C.text2 });
            y += 7;
        }

        /* =================== PARÂMETROS =================== */
        sectionTitle(sec++, 'Parâmetros e fontes de dados');
        const auto = (manual, autoSrc) => manual ? 'Informado pelo usuário' : autoSrc;
        const climatePeriod = src.climate_period ? `TerraClimate ${src.climate_period.start} a ${src.climate_period.end}` : 'TerraClimate';
        const pRows = [
            { cells: ['Cultura / sistema', cropLabel, 'Informado pelo usuário'] },
            { cells: ['Biomassa (palhada e raízes)', R.biomass_source === 'yield' ? `Produtividade: ${f(req.yield_main, 1)}${req.yield_second ? ' + ' + f(req.yield_second, 1) : ''} ${req.yield_unit === 't_ha' ? 't/ha' : 'sc/ha'}` : `NDVI médio ${f(META.ndvi_mean, 2)}`, R.biomass_source === 'yield' ? 'Informado pelo produtor' : ndviSrcTxt] },
            { cells: ['Estoque de C inicial (0–30 cm)', `${f(R.soc_stock_initial_tC_ha, 1)} tC/ha`, src.soc_stock === 'lab' ? 'Laudo de solo' : auto(req.soc_stock != null, soilSrcTxt)] },
        ];
        if (src.soil_lab && req.soil_lab) {
            pRows.push({ cells: ['Laudo de solo', `${LAB_UNIT[req.soil_lab.unit] || ''} ${f(req.soil_lab.value, 2)} · 0–${f(src.soil_lab.depth_cm, 0)} cm${src.soil_lab.bulk_density ? ` · dens. ${f(src.soil_lab.bulk_density, 2)} g/cm³${src.soil_lab.bulk_density_estimated ? ' (estimada)' : ''}` : ''}`, 'Informado pelo produtor'], muted: true });
        }
        pRows.push(
            { cells: ['Argila (0–30 cm)', `${f((META.clay_fraction_used ?? NaN) * 100, 1)}%`, auto(req.clay_fraction != null, claySrcTxt)] },
            { cells: ['Temperatura média anual', `${f(META.temperature_used, 1)} °C`, auto(req.temperature != null, climatePeriod)] },
            { cells: ['Precipitação anual', `${f(META.precipitation_used, 0)} mm`, auto(req.precipitation != null, climatePeriod)] },
            { cells: ['Regime climático (IPCC)', regimeTxt, 'IPCC 2019 (clima e altitude)'] },
            { cells: ['Imagens de satélite', `${fmtDate(req.start_date)} a ${fmtDate(req.end_date)}`, src.ndvi === 'sentinel2+landsat' ? 'Sentinel-2 + Landsat 8/9' : 'Sentinel-2 L2A (sem nuvens)'] },
        );
        if (LU) pRows.push({ cells: ['Histórico de uso da terra', `${LU.years[0]}–${LU.years[LU.years.length - 1]}`, 'MapBiomas Coleção 11 (30 m)'] });
        const bcal = R.calibration?.biome;
        if (bcal?.k_scale) pRows.push({ cells: ['Calibração do modelo', `K = ${f(bcal.k_scale, 3)}`, bcal.status === 'calibrated' ? `Experimentos · ${bcal.biome_label}` : 'Cerrado (proxy)'] });
        else if (R.calibration?.k_scale) pRows.push({ cells: ['Calibração do modelo', `K = ${f(R.calibration.k_scale, 3)}`, 'Experimentos de campo no Cerrado'] });
        table(['Parâmetro', 'Valor usado', 'Fonte'], pRows, [58, 64, CONTENT_W - 122]);

        /* =================== AVISOS =================== */
        const warns = (R.warnings || res.warnings || []).filter(Boolean);
        if (warns.length) {
            sectionTitle(sec++, 'Avisos sobre a precisão');
            warns.forEach(w => callout(w, 'warn'));
        }

        /* =================== METODOLOGIA =================== */
        sectionTitle(sec++, 'Metodologia');
        paragraph('O balanço de carbono é calculado com o modelo RothC-26.3 (Rothamsted), em passo mensal, na camada de 0–30 cm. A simulação parte do estoque de carbono atual do solo e do histórico de uso da terra desde 1985 (MapBiomas), e usa o clima mensal da região, os resíduos que entram no solo e o manejo adotado.');
        paragraph('A entrada de carbono é estimada pela biomassa da lavoura (produtividade informada ou NDVI do Sentinel-2), descontando a parte colhida e somando raízes e exsudatos. O efeito do preparo do solo, das plantas de cobertura, da adubação orgânica e da condição da pastagem segue os fatores do IPCC 2019 para o regime climático do local (tropical, subtropical ou de altitude).');
        paragraph('A velocidade de decomposição do modelo foi calibrada com medições de campo publicadas em Rio Verde e Montividiu (GO) (Corbeels et al., 2016, Scientific Reports 6:21450), com erro de cerca de 10% na validação em talhões independentes. A incerteza de cada resultado vem de 2.000 simulações Monte Carlo sobre os dados de entrada e os parâmetros do modelo.');
        ensure(30);
        y += 1;
        callout('Uso e limitações: este relatório é um diagnóstico indicativo para planejamento e priorização de áreas. Não substitui a amostragem de solo nem a verificação por terceiros exigidas para certificação de créditos de carbono. A precisão é maior no Cerrado, onde o modelo foi calibrado; nos demais biomas a margem de erro é ampliada até haver calibração local. Informar produtividade e laudo de solo melhora o resultado em qualquer região.', 'blue');
        paragraph('Fontes: Sentinel-2 (ESA) · Landsat 8/9 (USGS/NASA) · MapBiomas e MapBiomas Solo · IBGE · SoilGrids (ISRIC) · TerraClimate via Google Earth Engine · IPCC 2019, Vol. 4 · RothC-26.3 (Coleman & Jenkinson, 1996).', { size: 7.6, color: C.text3 });

        /* ---------- rodapé com paginação ---------- */
        const pages = doc.getNumberOfPages();
        for (let p = 1; p <= pages; p++) {
            doc.setPage(p);
            stroke(C.line); doc.setLineWidth(0.3); doc.line(M, PAGE_H - 12, PAGE_W - M, PAGE_H - 12);
            text(`CarbonBalance · ${code} · Gerado em ${dateStr} às ${timeStr}`, M, PAGE_H - 7.5, { size: 7.2, color: C.text3 });
            text(`Página ${p} de ${pages}`, PAGE_W - M, PAGE_H - 7.5, { size: 7.2, color: C.text3, align: 'right' });
        }

        doc.setProperties({ title: 'CarbonBalance - Relatório de carbono no solo', subject: 'Balanço de carbono no solo', creator: 'CarbonBalance', keywords: 'carbono, solo, RothC, Sentinel-2' });
        if (opts.save !== false) doc.save('CarbonBalance.pdf');
        return doc;
    }

    function fmtDate(iso) {
        if (!iso) return '–';
        const [y, m, d] = String(iso).slice(0, 10).split('-');
        return d ? `${d}/${m}/${y}` : iso;
    }
    function yesNo(v) { return v ? 'Sim' : 'Não'; }

    window.CarbonReport = { build };
})();
