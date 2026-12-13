/* Cross-Examine graph viewer.
 *
 * Client-only: no network calls, no build step, no dependencies.
 * Every displayed number is derived from the graph JSON at runtime.
 */
(() => {
  'use strict';

  const TYPE_META = {
    contradiction: { label: 'Contradiction', glyph: '≠' },
    precedence: { label: 'Precedence', glyph: '›' },
    duplicate: { label: 'Duplicate', glyph: '=' },
  };
  const TYPE_ORDER = Object.keys(TYPE_META);
  const SEVERITY_STROKE = { high: 2.6, medium: 1.9, low: 1.4 };
  const DOC_COLORS = ['#7c9cff', '#4fd1c5', '#c084fc', '#f5a524', '#f472b6', '#a3e635'];

  // Layout constants (pixels), not data.
  const L = {
    pad: 14,
    laneGap: 14,
    lanePad: 12,
    headW: 146,
    headH: 32,
    chipMin: 196,
    chipMax: 300,
    chipH: 62,
    gapX: 12,
    gapY: 10,
    narrow: 780,
  };

  const state = {
    graphs: Array.isArray(window.CX_GRAPHS) ? window.CX_GRAPHS : [],
    index: 0,
    graph: null,
    layout: null,
    geometries: new Map(),
    capture: false,
    selectedEdge: null,
    selectedClaim: null,
    selftest: false,
  };

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const esc = (value) => String(value == null ? '' : value).replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
  const pct = (value) => `${Math.round(value * 100)}%`;
  const docColor = (index) => DOC_COLORS[index % DOC_COLORS.length];
  const typeMeta = (type) => TYPE_META[type] || { label: String(type), glyph: '·' };
  const typeClass = (type) => `type-${type}`;
  const claimById = (id) => state.graph.claims.find((claim) => claim.claim_id === id);
  const edgeById = (id) => state.graph.edges.find((edge) => edge.edge_id === id);

  function docHash(clauseId) {
    return String(clauseId).split(':')[0];
  }

  function clauseSpan(clauseId) {
    const match = String(clauseId).match(/:(\d+)-(\d+)$/);
    return match ? { start: Number(match[1]), end: Number(match[2]) } : { start: 0, end: 0 };
  }

  function groupDocuments(graph) {
    const groups = new Map();
    for (const claim of graph.claims) {
      const hash = docHash(claim.clause_id);
      if (!groups.has(hash)) groups.set(hash, { hash, claims: [] });
      groups.get(hash).claims.push(claim);
    }
    const docs = Array.from(groups.values());
    docs.forEach((doc, index) => {
      doc.index = index;
      doc.claims.sort((a, b) => clauseSpan(a.clause_id).start - clauseSpan(b.clause_id).start);
    });
    return docs;
  }

  function countBy(items, pick) {
    const counts = {};
    for (const item of items) {
      const key = pick(item);
      counts[key] = (counts[key] || 0) + 1;
    }
    return counts;
  }

  /* ---------------- layout ---------------- */

  function computeLayout(width) {
    const docs = groupDocuments(state.graph);
    const narrow = width < L.narrow;
    const laneW = width - L.pad * 2;
    const positions = new Map();
    const lanes = [];
    let y = L.pad;

    docs.forEach((doc) => {
      const headW = narrow ? 0 : L.headW;
      const contentX = L.pad + L.lanePad + headW;
      const contentW = laneW - L.lanePad * 2 - headW;
      const cols = Math.max(1, Math.floor((contentW + L.gapX) / (L.chipMin + L.gapX)));
      const chipW = Math.min(L.chipMax, (contentW - (cols - 1) * L.gapX) / cols);
      const rows = Math.ceil(doc.claims.length / cols);
      const headH = narrow ? L.headH : 0;
      const contentH = rows * L.chipH + Math.max(0, rows - 1) * L.gapY;
      const laneH = Math.max(headH + contentH, L.chipH) + L.lanePad * 2;

      doc.claims.forEach((claim, i) => {
        const col = i % cols;
        const row = Math.floor(i / cols);
        const x = contentX + col * (chipW + L.gapX);
        const top = y + L.lanePad + headH + row * (L.chipH + L.gapY);
        positions.set(claim.claim_id, {
          x, y: top, w: chipW, h: L.chipH,
          cx: x + chipW / 2, cy: top + L.chipH / 2,
        });
      });

      lanes.push({ doc, x: L.pad, y, w: laneW, h: laneH, narrow });
      y += laneH + L.laneGap;
    });

    return { lanes, positions, docs, width, height: y - L.laneGap + L.pad, narrow };
  }

  /* ---------------- edge geometry ---------------- */

  const round = (value) => Math.round(value * 100) / 100;

  function cubicPoint(p1, c1, c2, p2, t) {
    const u = 1 - t;
    return {
      x: u * u * u * p1.x + 3 * u * u * t * c1.x + 3 * u * t * t * c2.x + t * t * t * p2.x,
      y: u * u * u * p1.y + 3 * u * u * t * c1.y + 3 * u * t * t * c2.y + t * t * t * p2.y,
    };
  }

  function edgeGeometry(a, b) {
    const sameRow = Math.abs(a.cy - b.cy) < 1;
    let p1;
    let p2;
    let c1;
    let c2;

    if (sameRow) {
      const right = b.cx >= a.cx;
      p1 = { x: right ? a.x + a.w : a.x, y: a.cy };
      p2 = { x: right ? b.x : b.x + b.w, y: b.cy };
      const k = Math.min(140, Math.max(6, Math.abs(p2.x - p1.x) * 0.45));
      const dir = right ? 1 : -1;
      c1 = { x: p1.x + dir * k, y: p1.y };
      c2 = { x: p2.x - dir * k, y: p2.y };
    } else {
      const down = b.cy > a.cy;
      p1 = { x: a.cx, y: down ? a.y + a.h : a.y };
      p2 = { x: b.cx, y: down ? b.y : b.y + b.h };
      const k = Math.min(130, Math.max(10, Math.abs(p2.y - p1.y) * 0.38));
      const dir = down ? 1 : -1;
      c1 = { x: p1.x, y: p1.y + dir * k };
      c2 = { x: p2.x, y: p2.y - dir * k };
    }

    return {
      d: `M ${round(p1.x)} ${round(p1.y)} C ${round(c1.x)} ${round(c1.y)}, ${round(c2.x)} ${round(c2.y)}, ${round(p2.x)} ${round(p2.y)}`,
      p1, c1, c2, p2,
      mid: cubicPoint(p1, c1, c2, p2, 0.5),
    };
  }

  // Deterministic label placement: walk along the curve until the label pill
  // does not collide with one already placed.
  function labelPoint(geometry, taken) {
    const candidates = [0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74];
    for (const t of candidates) {
      const point = cubicPoint(geometry.p1, geometry.c1, geometry.c2, geometry.p2, t);
      const clear = taken.every((other) => Math.hypot(other.x - point.x, other.y - point.y) >= 24);
      if (clear) return point;
    }
    return geometry.mid;
  }

  function computeGeometries() {
    const geometries = new Map();
    for (const edge of state.graph.edges) {
      const a = state.layout.positions.get(edge.a_claim);
      const b = state.layout.positions.get(edge.b_claim);
      if (a && b) geometries.set(edge.edge_id, edgeGeometry(a, b));
    }
    return geometries;
  }

  /* ---------------- rendering: chrome ---------------- */

  function renderCaseChip() {
    const graph = state.graph;
    $('#case-chip').innerHTML = `
      <span class="chip-key">case</span><span class="chip-val">${esc(graph.case_id)}</span>
      <span class="chip-sep">/</span>
      <span class="chip-key">schema</span><span class="chip-val">${esc(graph.schema_version)}</span>`;
  }

  function renderPicker() {
    const picker = $('#graph-picker');
    picker.innerHTML = '';
    state.graphs.forEach((entry, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `seg-btn${index === state.index ? ' is-on' : ''}`;
      button.textContent = entry.label;
      button.setAttribute('aria-pressed', String(index === state.index));
      button.addEventListener('click', () => switchGraph(index));
      picker.appendChild(button);
    });
  }

  function renderCaptureButton() {
    const button = $('#capture-toggle');
    button.textContent = state.capture ? 'Exit capture' : 'Capture mode';
    button.setAttribute('aria-pressed', String(state.capture));
  }

  function renderLegend() {
    const legend = $('#legend');
    const present = TYPE_ORDER.filter((type) => state.graph.edges.some((edge) => edge.type === type));
    legend.innerHTML = present.map((type) => {
      const count = state.graph.edges.filter((edge) => edge.type === type).length;
      return `<span class="legend-item ${typeClass(type)}"><i class="type-dot"></i>${esc(typeMeta(type).label)}<b class="count">${count}</b></span>`;
    }).join('');
  }

  /* ---------------- rendering: lanes and claims ---------------- */

  function renderLanes() {
    const lanesEl = $('#lanes');
    lanesEl.innerHTML = '';

    state.layout.lanes.forEach((lane) => {
      const laneEl = document.createElement('section');
      laneEl.className = `lane${lane.narrow ? ' is-narrow' : ''}`;
      laneEl.style.cssText = `left:${lane.x}px;top:${lane.y}px;width:${lane.w}px;height:${lane.h}px;--doc-color:${docColor(lane.doc.index)}`;
      const count = lane.doc.claims.length;
      laneEl.innerHTML = `
        <header class="lane-head">
          <span class="lane-name"><i class="doc-dot"></i>Document ${lane.doc.index + 1}</span>
          <span class="lane-hash">${esc(lane.doc.hash)}</span>
          <span class="lane-count count">${count} claim${count === 1 ? '' : 's'}</span>
        </header>`;
      lanesEl.appendChild(laneEl);

      lane.doc.claims.forEach((claim) => {
        const pos = state.layout.positions.get(claim.claim_id);
        const span = clauseSpan(claim.clause_id);
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'claim';
        chip.dataset.claim = claim.claim_id;
        chip.style.cssText = `left:${pos.x}px;top:${pos.y}px;width:${pos.w}px;height:${pos.h}px;--doc-color:${docColor(lane.doc.index)}`;
        chip.innerHTML = `
          <span class="claim-top">
            <span><b class="claim-id">${esc(claim.claim_id)}</b> <span class="claim-span">${span.start}–${span.end}</span></span>
            <span class="badge">${esc(claim.modality)}</span>
          </span>
          <span class="claim-subject">${esc(claim.subject)}</span>
          <span class="claim-line">${esc(claim.predicate)}${claim.value ? ` <span class="claim-value">· ${esc(claim.value)}</span>` : ''}</span>`;
        chip.addEventListener('click', () => selectClaim(claim.claim_id));
        lanesEl.appendChild(chip);
      });
    });
  }

  /* ---------------- rendering: edges ---------------- */

  const SVG_NS = 'http://www.w3.org/2000/svg';

  function svgEl(name, attrs) {
    const el = document.createElementNS(SVG_NS, name);
    for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
    return el;
  }

  function edgeOpacity(edge) {
    const confidence = Number(edge.confidence);
    const value = Number.isFinite(confidence) ? 0.3 + confidence * 0.55 : 0.6;
    return Math.min(1, Math.max(0.25, value)).toFixed(2);
  }

  function renderEdges() {
    const svg = $('#edges');
    svg.innerHTML = '';
    svg.setAttribute('viewBox', `0 0 ${state.layout.width} ${state.layout.height}`);

    for (const edge of state.graph.edges) {
      const geometry = state.geometries.get(edge.edge_id);
      if (!geometry) continue;
      const group = svgEl('g', { class: 'edge-group', 'data-edge': edge.edge_id });

      const visible = svgEl('path', { class: `edge ${typeClass(edge.type)}`, d: geometry.d });
      visible.style.setProperty('--base-opacity', edgeOpacity(edge));
      visible.style.setProperty('--stroke-w', SEVERITY_STROKE[edge.severity] || 1.6);

      const hit = svgEl('path', {
        class: 'edge-hit',
        d: geometry.d,
        tabindex: '0',
        role: 'button',
        'aria-label': `${typeMeta(edge.type).label} relation ${edge.edge_id} between ${edge.a_claim} and ${edge.b_claim}`,
      });

      group.append(visible, hit);

      group.addEventListener('mouseenter', (event) => showEdgeTooltip(edge, event.clientX, event.clientY));
      group.addEventListener('mousemove', (event) => moveTooltip(event.clientX, event.clientY));
      group.addEventListener('mouseleave', hideTooltip);
      group.addEventListener('click', () => selectEdge(edge.edge_id));
      hit.addEventListener('focus', () => {
        const rect = $('#canvas').getBoundingClientRect();
        showEdgeTooltip(edge, rect.left + geometry.mid.x, rect.top + geometry.mid.y);
      });
      hit.addEventListener('blur', hideTooltip);
      hit.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          selectEdge(edge.edge_id);
        }
      });

      svg.appendChild(group);
    }
  }

  function renderEdgeLabels() {
    const layer = $('#edge-labels');
    layer.innerHTML = '';
    const taken = [];

    for (const edge of state.graph.edges) {
      const geometry = state.geometries.get(edge.edge_id);
      if (!geometry) continue;
      const point = labelPoint(geometry, taken);
      taken.push(point);
      const label = document.createElement('button');
      label.type = 'button';
      label.className = `edge-label ${typeClass(edge.type)}`;
      label.dataset.edge = edge.edge_id;
      label.style.left = `${point.x}px`;
      label.style.top = `${point.y}px`;
      label.title = `${typeMeta(edge.type).label} · ${pct(edge.confidence)}`;
      label.setAttribute('aria-label', `${typeMeta(edge.type).label} relation ${edge.edge_id}, confidence ${pct(edge.confidence)}`);
      label.textContent = typeMeta(edge.type).glyph;
      label.addEventListener('mouseenter', (event) => showEdgeTooltip(edge, event.clientX, event.clientY));
      label.addEventListener('mousemove', (event) => moveTooltip(event.clientX, event.clientY));
      label.addEventListener('mouseleave', hideTooltip);
      label.addEventListener('click', () => selectEdge(edge.edge_id));
      layer.appendChild(label);
    }
  }

  /* ---------------- tooltip ---------------- */

  function edgeTooltipHtml(edge) {
    const a = claimById(edge.a_claim);
    const b = claimById(edge.b_claim);
    return `
      <div class="tip-head ${typeClass(edge.type)}"><i class="type-dot"></i><b>${esc(typeMeta(edge.type).label)}</b><span class="tip-id">${esc(edge.edge_id)}</span></div>
      <div class="tip-pair">
        <span class="mono">${esc(edge.a_claim)}</span>${a ? `<span class="tip-sub">${esc(a.subject)}</span>` : ''}
        <span class="tip-arrow">↔</span>
        <span class="mono">${esc(edge.b_claim)}</span>${b ? `<span class="tip-sub">${esc(b.subject)}</span>` : ''}
      </div>
      <div class="tip-body">${edge.rationale ? esc(edge.rationale) : '<span class="muted">No rationale in this graph.</span>'}</div>
      <div class="tip-meta"><span class="badge">${esc(edge.severity)}</span><span>confidence ${pct(edge.confidence)}</span></div>`;
  }

  function showEdgeTooltip(edge, x, y) {
    const tooltip = $('#tooltip');
    tooltip.innerHTML = edgeTooltipHtml(edge);
    tooltip.hidden = false;
    moveTooltip(x, y);
  }

  function moveTooltip(x, y) {
    const tooltip = $('#tooltip');
    if (tooltip.hidden) return;
    const pad = 14;
    const rect = tooltip.getBoundingClientRect();
    let left = x + pad;
    let top = y + pad;
    if (left + rect.width > window.innerWidth - 8) left = x - rect.width - pad;
    if (top + rect.height > window.innerHeight - 8) top = y - rect.height - pad;
    tooltip.style.left = `${Math.max(8, left)}px`;
    tooltip.style.top = `${Math.max(8, top)}px`;
  }

  function hideTooltip() {
    $('#tooltip').hidden = true;
  }

  /* ---------------- inspector ---------------- */

  function renderInspector() {
    const inspector = $('#inspector');
    if (state.selectedEdge) {
      inspector.innerHTML = edgeDetail(state.selectedEdge);
    } else if (state.selectedClaim) {
      inspector.innerHTML = claimDetail(state.selectedClaim);
    } else {
      inspector.innerHTML = overview();
    }
  }

  function overview() {
    const graph = state.graph;
    const docs = state.layout.docs;
    const byType = countBy(graph.edges, (edge) => edge.type);
    const totalEdges = graph.edges.length || 1;

    const typeRows = TYPE_ORDER.filter((type) => byType[type]).map((type) => `
      <div class="bar-row ${typeClass(type)}">
        <span class="bar-label"><i class="type-dot"></i>${esc(typeMeta(type).label)}</span>
        <span class="bar-track"><span class="bar-fill" style="width:${(byType[type] / totalEdges) * 100}%"></span></span>
        <b>${byType[type]}</b>
      </div>`).join('');

    return `
      <div class="insp-section">
        <div class="insp-kicker">Overview</div>
        <h2 class="insp-title">${esc(graph.case_id)}</h2>
        <div class="meta-row"><span>schema version</span><b>${esc(graph.schema_version)}</b></div>
        <div class="stats">
          <div class="stat"><b class="count">${docs.length}</b><span>documents</span></div>
          <div class="stat"><b class="count">${graph.claims.length}</b><span>claims</span></div>
          <div class="stat"><b class="count">${graph.edges.length}</b><span>relations</span></div>
        </div>
      </div>
      <div class="insp-section">
        <div class="insp-kicker">Relations by type</div>
        ${typeRows || '<div class="muted">No relations in this graph.</div>'}
      </div>
      <div class="insp-section">
        <div class="insp-kicker">Documents</div>
        ${docs.map((doc) => `
          <div class="doc-row">
            <i class="doc-dot" style="--doc-color:${docColor(doc.index)}"></i>
            <span class="mono">${esc(doc.hash)}</span>
            <span class="count">${doc.claims.length}</span>
          </div>`).join('')}
      </div>
      <div class="insp-section insp-hint">
        Select a relation in the map to inspect the clause pair, ids, rationale and confidence. Select a claim to see every relation it participates in.
      </div>`;
  }

  function claimCard(claim, tag) {
    if (!claim) return '';
    const span = clauseSpan(claim.clause_id);
    return `
      <button class="claim-card" type="button" data-claim="${esc(claim.claim_id)}">
        <span class="claim-card-head"><span class="pair-tag">${tag}</span>${esc(claim.claim_id)}<span class="claim-card-clause">${esc(claim.clause_id)}</span></span>
        <span class="claim-card-subject">${esc(claim.subject)}</span>
        <span class="claim-card-line">${esc(claim.predicate)}${claim.value ? ` · ${esc(claim.value)}` : ''}</span>
        <span class="claim-card-line">span ${span.start}–${span.end} · ${esc(claim.polarity)} · ${esc(claim.modality)}</span>
      </button>`;
  }

  function edgeDetail(edgeId) {
    const edge = edgeById(edgeId);
    if (!edge) return overview();
    const a = claimById(edge.a_claim);
    const b = claimById(edge.b_claim);
    return `
      <div class="insp-head">
        <button class="back" type="button" data-back>← Overview</button>
        <span class="pill ${typeClass(edge.type)}">${esc(typeMeta(edge.type).label)}</span>
      </div>
      <div class="insp-section">
        <div class="insp-kicker">${esc(edge.edge_id)}</div>
        <h2 class="insp-title">${esc(typeMeta(edge.type).label)}</h2>
        <div class="kv"><span>severity</span><b class="badge">${esc(edge.severity)}</b></div>
        <div class="kv"><span>confidence</span><b>${pct(edge.confidence)}</b></div>
        <div class="conf-track"><span style="width:${Math.max(0, Math.min(1, edge.confidence)) * 100}%"></span></div>
      </div>
      <div class="insp-section">
        <div class="insp-kicker">Rationale</div>
        <blockquote class="rationale">${edge.rationale ? esc(edge.rationale) : '<span class="muted">No rationale in this graph.</span>'}</blockquote>
      </div>
      <div class="insp-section">
        <div class="insp-kicker">Clause pair</div>
        ${claimCard(a, 'A')}
        <div class="pair-link" aria-hidden="true"></div>
        ${claimCard(b, 'B')}
      </div>`;
  }

  function claimDetail(claimId) {
    const claim = claimById(claimId);
    if (!claim) return overview();
    const span = clauseSpan(claim.clause_id);
    const relations = state.graph.edges.filter((edge) => edge.a_claim === claim.claim_id || edge.b_claim === claim.claim_id);
    const relationRows = relations.map((edge) => {
      const otherId = edge.a_claim === claim.claim_id ? edge.b_claim : edge.a_claim;
      const other = claimById(otherId);
      return `
        <button class="rel-row" type="button" data-edge="${esc(edge.edge_id)}">
          <i class="type-dot ${typeClass(edge.type)}"></i>
          <span class="rel-main">${esc(typeMeta(edge.type).label)} <span class="mono">${esc(otherId)}</span></span>
          <span class="rel-sub">${other ? esc(other.subject) : ''}</span>
          <span class="rel-conf">${pct(edge.confidence)}</span>
        </button>`;
    }).join('');

    return `
      <div class="insp-head">
        <button class="back" type="button" data-back>← Overview</button>
        <span class="pill">${esc(claim.modality)}</span>
      </div>
      <div class="insp-section">
        <div class="insp-kicker">${esc(claim.claim_id)}</div>
        <h2 class="insp-title">${esc(claim.subject)}</h2>
        <div class="kv"><span>clause</span><b>${esc(claim.clause_id)}</b></div>
        <div class="kv"><span>document</span><b>${esc(docHash(claim.clause_id))}</b></div>
        <div class="kv"><span>span</span><b>${span.start}–${span.end}</b></div>
        <div class="kv"><span>predicate</span><b>${esc(claim.predicate)}</b></div>
        <div class="kv"><span>value</span><b>${esc(claim.value) || '—'}</b></div>
        <div class="kv"><span>polarity</span><b>${esc(claim.polarity)}</b></div>
        <div class="kv"><span>modality</span><b>${esc(claim.modality)}</b></div>
      </div>
      <div class="insp-section">
        <div class="insp-kicker">Relations</div>
        ${relationRows || '<div class="muted">No relations for this claim.</div>'}
      </div>`;
  }

  /* ---------------- selection ---------------- */

  function selectEdge(edgeId) {
    state.selectedEdge = edgeId;
    state.selectedClaim = null;
    $('#inspector').scrollTop = 0;
    renderInspector();
    applySelection();
  }

  function selectClaim(claimId) {
    state.selectedClaim = claimId;
    state.selectedEdge = null;
    $('#inspector').scrollTop = 0;
    renderInspector();
    applySelection();
  }

  function clearSelection() {
    state.selectedEdge = null;
    state.selectedClaim = null;
    renderInspector();
    applySelection();
  }

  function applySelection() {
    const canvas = $('#canvas');
    const activeEdge = state.selectedEdge ? edgeById(state.selectedEdge) : null;
    const activeClaim = state.selectedClaim ? claimById(state.selectedClaim) : null;
    canvas.classList.toggle('has-focus', Boolean(activeEdge || activeClaim));

    const isActiveEdge = (edge) => {
      if (!edge) return false;
      if (activeEdge) return edge.edge_id === activeEdge.edge_id;
      if (activeClaim) return edge.a_claim === activeClaim.claim_id || edge.b_claim === activeClaim.claim_id;
      return false;
    };

    $$('.edge-group').forEach((group) => {
      group.classList.toggle('is-active', isActiveEdge(edgeById(group.dataset.edge)));
    });
    $$('.edge-label').forEach((label) => {
      label.classList.toggle('is-active', isActiveEdge(edgeById(label.dataset.edge)));
    });
    $$('.claim').forEach((chip) => {
      const claim = claimById(chip.dataset.claim);
      let active = false;
      if (activeClaim) active = claim.claim_id === activeClaim.claim_id;
      else if (activeEdge) active = claim.claim_id === activeEdge.a_claim || claim.claim_id === activeEdge.b_claim;
      chip.classList.toggle('is-active', active);
    });
  }

  /* ---------------- capture mode ---------------- */

  function setCapture(on) {
    state.capture = on;
    document.body.classList.toggle('capture', on);
    if (on) {
      state.selectedEdge = null;
      state.selectedClaim = null;
      hideTooltip();
    }
    renderCaptureButton();
    renderInspector();
    applySelection();
    // The inspector disappears in capture mode, so the canvas gets wider.
    requestAnimationFrame(render);
  }

  /* ---------------- graph switching ---------------- */

  function switchGraph(index) {
    if (index === state.index) return;
    state.index = index;
    state.graph = state.graphs[index].graph;
    state.selectedEdge = null;
    state.selectedClaim = null;
    render();
  }

  /* ---------------- render ---------------- */

  function render() {
    if (!state.graph) return;
    hideTooltip();
    const canvas = $('#canvas');
    const width = Math.max(320, canvas.clientWidth);
    state.layout = computeLayout(width);
    canvas.style.height = `${state.layout.height}px`;
    state.geometries = computeGeometries();
    renderCaseChip();
    renderPicker();
    renderCaptureButton();
    renderLanes();
    renderEdges();
    renderEdgeLabels();
    renderLegend();
    renderInspector();
    applySelection();
    if (state.selftest) runSelfTest();
  }

  /* ---------------- self test (?selftest=1) ---------------- */

  function isVisible(el) {
    if (!el) return false;
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) < 0.05) return false;
    return el.getClientRects().length > 0;
  }

  function runSelfTest() {
    const graph = state.graph;
    const claimIds = new Set(graph.claims.map((claim) => claim.claim_id));
    const missingClaims = graph.claims
      .filter((claim) => !document.querySelector(`.claim[data-claim="${claim.claim_id}"]`))
      .map((claim) => claim.claim_id);
    const missingEdges = graph.edges
      .filter((edge) => !document.querySelector(`.edge-group[data-edge="${edge.edge_id}"]`))
      .map((edge) => edge.edge_id);
    const brokenEdges = graph.edges
      .filter((edge) => !claimIds.has(edge.a_claim) || !claimIds.has(edge.b_claim))
      .map((edge) => edge.edge_id);
    const renderedNodes = $$('.claim').length;
    const renderedEdges = $$('.edge-group').length;
    const captureHidden = state.capture ? {
      counts_visible: $$('.count').filter(isVisible).length,
      badges_visible: $$('.badge').filter(isVisible).length,
      edge_labels_visible: $$('.edge-label').filter(isVisible).length,
    } : null;
    const ok = missingClaims.length === 0
      && missingEdges.length === 0
      && brokenEdges.length === 0
      && renderedNodes === graph.claims.length
      && renderedEdges === graph.edges.length
      && (!captureHidden || (captureHidden.counts_visible === 0
        && captureHidden.badges_visible === 0
        && captureHidden.edge_labels_visible === 0));

    const result = {
      graph: state.graphs[state.index].id,
      case_id: graph.case_id,
      schema_version: graph.schema_version,
      capture: state.capture,
      documents: state.layout.docs.length,
      claims: { expected: graph.claims.length, rendered: renderedNodes, missing: missingClaims },
      edges: { expected: graph.edges.length, rendered: renderedEdges, missing: missingEdges, broken: brokenEdges },
      capture_hidden: captureHidden,
      ok,
    };

    let pre = document.getElementById('selftest');
    if (!pre) {
      pre = document.createElement('pre');
      pre.id = 'selftest';
      pre.hidden = true;
      document.body.appendChild(pre);
    }
    pre.textContent = `${JSON.stringify(result, null, 2)}\n${ok ? 'SELFTEST PASS' : 'SELFTEST FAIL'}`;
    document.title = `${ok ? 'SELFTEST PASS' : 'SELFTEST FAIL'} · Cross-Examine`;
  }

  /* ---------------- wiring ---------------- */

  function bindEvents() {
    $('#capture-toggle').addEventListener('click', () => setCapture(!state.capture));
    $('#capture-exit').addEventListener('click', () => setCapture(false));

    $('#inspector').addEventListener('click', (event) => {
      const back = event.target.closest('[data-back]');
      if (back) {
        clearSelection();
        return;
      }
      const claimTarget = event.target.closest('[data-claim]');
      if (claimTarget) {
        selectClaim(claimTarget.dataset.claim);
        return;
      }
      const edgeTarget = event.target.closest('[data-edge]');
      if (edgeTarget) selectEdge(edgeTarget.dataset.edge);
    });

    document.addEventListener('keydown', (event) => {
      const target = event.target;
      const typing = target instanceof HTMLElement && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable);
      if (typing || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === 'c' || event.key === 'C') {
        setCapture(!state.capture);
      } else if (event.key === 'Escape') {
        if (state.capture) setCapture(false);
        else clearSelection();
      }
    });
  }

  function init() {
    if (!state.graphs.length) {
      document.body.innerHTML = '<p style="padding:24px;font-family:sans-serif">No graph data found. Run <code>python3 graph/build-data.py</code>.</p>';
      return;
    }

    const params = new URLSearchParams(window.location.search);
    const graphParam = params.get('graph');
    if (graphParam) {
      const index = state.graphs.findIndex((entry) => entry.id === graphParam);
      if (index >= 0) state.index = index;
    }
    state.graph = state.graphs[state.index].graph;
    state.capture = params.get('capture') === '1' || params.get('capture') === 'true';
    state.selftest = params.get('selftest') === '1';

    const edgeParam = params.get('edge');
    if (edgeParam && edgeById(edgeParam)) state.selectedEdge = edgeParam;
    const claimParam = params.get('claim');
    if (claimParam && claimById(claimParam)) state.selectedClaim = claimParam;

    document.body.classList.toggle('capture', state.capture);
    bindEvents();
    render();

    let resizeTimer;
    window.addEventListener('resize', () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(render, 120);
    });
  }

  // Small automation surface for the demo pipeline and screenshots.
  window.cxViewer = {
    selectEdge,
    selectClaim,
    clearSelection,
    setCapture,
    switchGraph,
    getState: () => ({
      graph: state.graphs[state.index].id,
      capture: state.capture,
      selectedEdge: state.selectedEdge,
      selectedClaim: state.selectedClaim,
    }),
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
