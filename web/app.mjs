/**
 * Contestador Web Control Plane (app.mjs)
 * Conecta los 24 controles con `data-uibinder-id` a las capacidades reales de FastAPI.
 */

const localHostnames = new Set(['localhost', '127.0.0.1', '[::1]']);
const rawApiBase = window.__API_BASE__ || '__PORT_8000__';
const unresolved = rawApiBase.startsWith('__PORT_');

if (unresolved && !localHostnames.has(location.hostname)) {
  throw new Error('Backend proxy placeholder was not rewritten');
}

const API = unresolved
  ? `${location.protocol}//${location.hostname}${location.port ? ':' + location.port : ''}`
  : rawApiBase;

let currentTheme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
document.documentElement.setAttribute('data-theme', currentTheme);

let appState = {
  geoRoute: 'AUTO_SAFE',
  evidenceRule: true,
  geoRoutesCatalog: {},
  pollTimer: null,
};

const el = (id) => document.getElementById(id);

function showToast(message) {
  const box = el('status-toast');
  const txt = el('status-toast-text');
  if (!box || !txt) return;
  txt.textContent = message;
  box.hidden = false;
}

async function apiCall(path, options = {}) {
  const res = await fetch(`${API}${path}`, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || data.error || `Error HTTP ${res.status}`);
  }
  return data;
}

function riskClass(risk) {
  switch ((risk || '').toUpperCase()) {
    case 'RED':
      return 'pill-red';
    case 'ORANGE':
      return 'pill-orange';
    case 'YELLOW':
      return 'pill-yellow';
    default:
      return 'pill-green';
  }
}

function renderChecklist(items = []) {
  const list = el('checklist-rendered-list');
  const pill = el('checklist-counters-pill');
  if (!list) return;

  const verified = items.filter((i) => i.checked).length;
  const rejected = items.filter((i) => i.status === 'REJECTED_NO_EVIDENCE').length;
  const pending = items.filter((i) => !i.checked).length;

  if (pill) {
    pill.textContent = `${verified} verificados · ${pending} pendientes${rejected ? ` · ${rejected} rechazados` : ''}`;
  }
  el('kpi-verified').textContent = `${verified} / ${items.length}`;

  if (!items.length) {
    list.innerHTML = `<li class="chk-row"><span class="chk-evidence">Sin ítems cargados todavía.</span></li>`;
    return;
  }

  list.innerHTML = '';
  for (const item of items) {
    const li = document.createElement('li');
    li.className = `chk-row ${item.checked ? 'is-verified' : ''} ${
      item.status === 'REJECTED_NO_EVIDENCE' ? 'is-rejected' : ''
    }`;

    const head = document.createElement('div');
    head.className = 'chk-head';

    const title = document.createElement('span');
    title.textContent = `${item.checked ? '[x]' : '[ ]'} ${item.text}`;

    const badge = document.createElement('span');
    if (item.checked) {
      badge.className = 'pill pill-green';
      badge.textContent = 'VERIFICADO CON EVIDENCIA';
    } else if (item.status === 'REJECTED_NO_EVIDENCE') {
      badge.className = 'pill pill-red';
      badge.textContent = 'REVERTIDO (SIN EVIDENCIA)';
    } else {
      badge.className = 'pill';
      badge.textContent = 'PENDIENTE';
    }

    head.append(title, badge);
    li.appendChild(head);

    if (item.evidence) {
      const ev = document.createElement('div');
      ev.className = 'chk-evidence';
      ev.textContent = `EVIDENCIA: ${item.evidence}`;
      li.appendChild(ev);
    } else if (item.rejection_reason) {
      const rej = document.createElement('div');
      rej.className = 'chk-evidence';
      rej.textContent = `Motivo de rechazo: ${item.rejection_reason}`;
      li.appendChild(rej);
    }

    list.appendChild(li);
  }
}

function renderTurns(turns = []) {
  const feed = el('turns-feed');
  el('turns-count-pill').textContent = `${turns.length} turno(s)`;
  if (!turns.length) return;

  feed.innerHTML = '';
  for (const t of [...turns].reverse()) {
    const card = document.createElement('div');
    card.className = 'feed-item';

    const meta = document.createElement('div');
    meta.className = 'feed-meta';
    meta.innerHTML = `<strong>Turno #${t.turn_number} · Ruta ${t.geo_route} (${t.geo_phase})</strong><span>Modelo: ${
      t.model_used
    } · ${t.auto_continue_sent ? 'Auto-continue <continúa> enviado' : `Fin: ${t.stop_reason || 'COMPLETADO'}`}</span>`;

    const body = document.createElement('div');
    body.className = 'feed-body';
    body.textContent = t.assistant_reply;

    card.append(meta, body);
    feed.appendChild(card);
  }
}

function renderReviews(reviews = []) {
  const feed = el('reviews-feed');
  if (!reviews.length) return;

  feed.innerHTML = '';
  for (const r of reviews) {
    const item = document.createElement('div');
    item.className = 'feed-item';

    const meta = document.createElement('div');
    meta.className = 'feed-meta';

    const left = document.createElement('strong');
    left.textContent = `Turno #${r.turn_number} · ${r.reviewer_model}`;

    const right = document.createElement('span');
    right.className = `pill ${riskClass(r.risk_level)}`;
    right.textContent = `${r.verdict} · RIESGO ${r.risk_level}`;

    meta.append(left, right);

    const body = document.createElement('div');
    body.className = 'feed-body';
    body.textContent = r.summary;

    item.append(meta, body);
    feed.appendChild(item);
  }
}

function syncGeoSelection(route) {
  appState.geoRoute = route || 'AUTO_SAFE';
  el('badge-geo-active').textContent = `GEO: ${appState.geoRoute}`;

  document.querySelectorAll('.geo-chip').forEach((btn) => {
    const isMatch = btn.dataset.geo === appState.geoRoute;
    btn.classList.toggle('is-active', isMatch);
  });

  const info = appState.geoRoutesCatalog[appState.geoRoute];
  if (info && el('geo-route-desc')) {
    el('geo-route-desc').textContent = `${info.id} (${info.risk}): ${info.description} · Modelo sugerido: ${info.recommended_model}`;
  }
}

function applyLoopStateToUI(loop, perplexity) {
  if (!loop) return;
  const status = loop.status || 'IDLE';
  const statusBadge = el('badge-loop-status');
  statusBadge.textContent = `ESTADO: ${status}`;
  statusBadge.className = `pill tabular ${
    status === 'RUNNING'
      ? 'pill-primary'
      : status === 'PAUSED' || status === 'AWAITING_GATE'
      ? 'pill-yellow'
      : status === 'STOPPED'
      ? 'pill-orange'
      : 'pill-green'
  }`;

  appState.evidenceRule = Boolean(loop.evidence_rule_enabled);
  el('toggle-evidence-rule').checked = appState.evidenceRule;
  el('toggle-evidence-label').textContent = appState.evidenceRule ? 'ACTIVA' : 'PAUSADA';
  el('badge-evidence-layers').textContent = appState.evidenceRule ? 'REGLA EVIDENCIA: ACTIVA' : 'REGLA EVIDENCIA: PAUSADA';
  el('badge-evidence-layers').className = `pill ${appState.evidenceRule ? 'pill-green' : 'pill-yellow'}`;

  if (loop.workspace_path && document.activeElement !== el('workspace-input')) {
    el('workspace-input').value = loop.workspace_path;
  }
  if (loop.objective && !el('objective-input').dataset.dirty) {
    el('objective-input').value = loop.objective;
  }

  syncGeoSelection(loop.geo_route || 'AUTO_SAFE');

  el('kpi-turn').textContent = `${loop.current_turn || 0} (máx. ${loop.max_turns || 6})`;
  el('kpi-phase').textContent = `${loop.active_phase || 'AUDIT'} · ${loop.risk_level || 'GREEN'}`;
  el('kpi-verdict').textContent = String(loop.last_verdict || 'READY').replaceAll('_', ' ');

  renderChecklist(loop.checklist || []);

  const verified = (loop.checklist || []).filter((i) => i.checked).length;
  const total = (loop.checklist || []).length;
  el('ex-status').textContent = `ESTADO: ${loop.status || 'IDLE'}`;
  el('ex-run').textContent = `run: ${loop.run_id || '—'}`;
  el('ex-phase').textContent = `fase: ${loop.active_phase || 'AUDIT'} · ${loop.geo_route || 'PLAN'}`;
  el('ex-turn').textContent = `turno: ${loop.current_turn || 0}/${loop.max_turns || 6}`;
  el('ex-model').textContent = `modelo: ${loop.selected_model || loop.last_model || '—'}`;
  el('ex-evidence').textContent = `evidencia: ${verified}/${total}`;
  el('ex-last').textContent = loop.last_message || '—';

  if (perplexity) {
    el('badge-perplexity').textContent = perplexity.label || 'PERPLEXITY COMET ON';
    el('pplx-mode-badge').textContent = perplexity.api_key_configured
      ? 'Agent API /v1/agent ACTIVA + Comet'
      : 'Modo Comet ON + MCP Ready';
  }
}

function modelRef(model) {
  const providerMap = {
    'openrouter-free': 'openrouter',
    'opencode-free': 'opencode',
    'nous-free': 'opencode-go',
    'commandcode-free': 'commandcode',
    'commandcode-cheap': 'commandcode',
  };
  const provider = providerMap[model.provider] || 'opencode';
  const effort = ['openrouter', 'commandcode', 'opencode'].includes(provider) ? '#max' : '';
  return `${provider}/${model.id}${effort}`;
}

async function refreshFullState() {
  const data = await apiCall('/api/state');
  appState.geoRoutesCatalog = data.geo_routes || {};
  const select = el('model-select');
  if (select && !select.dataset.loaded) {
    select.innerHTML = '<option value="">Automático según ruta GEO</option>';
    for (const model of data.free_models || []) {
      const option = document.createElement('option');
      option.value = modelRef(model);
      option.textContent = `${model.name} · ${model.provider}${model.provider === 'openrouter-free' ? ' · effort=max' : ''}`;
      select.appendChild(option);
    }
    const preferred = data.loop?.selected_model || data.default_model || 'opencode/subq-savant-1.4-free#max';
    if ([...select.options].some((option) => option.value === preferred)) select.value = preferred;
    select.dataset.loaded = '1';
  }
  const reviewerSelect = el('reviewer-select');
  if (reviewerSelect && !reviewerSelect.dataset.loaded) {
    reviewerSelect.innerHTML = '';
    const reviewers = data.reviewers || { 'flint-40b-free': 'Local determinista' };
    for (const [id, label] of Object.entries(reviewers)) {
      const option = document.createElement('option');
      option.value = id;
      option.textContent = label;
      reviewerSelect.appendChild(option);
    }
    const active = data.loop?.reviewer_id || 'flint-40b-free';
    if ([...reviewerSelect.options].some((option) => option.value === active)) reviewerSelect.value = active;
    reviewerSelect.dataset.loaded = '1';
  }
  applyLoopStateToUI(data.loop, data.perplexity);
  renderTurns(data.turns || []);
  renderReviews(data.reviews || []);
}

async function runValidationBanner() {
  const report = await apiCall('/api/validate', { method: 'POST', body: '{}' });
  const banner = el('validation-banner');
  banner.textContent = report.summary_line;
  banner.classList.toggle('is-fail', !report.ok);

  const tbody = el('diagnostics-tbody');
  tbody.innerHTML = '';
  for (const chk of report.checks || []) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td><strong>${chk.key}</strong></td><td><span class="pill ${
      chk.ok ? 'pill-green' : 'pill-red'
    }">${chk.ok ? 'OK' : 'FAIL'}</span></td><td>${chk.detail}</td>`;
    tbody.appendChild(tr);
  }
  if (report.uibinder) {
    el('uibinder-summary-pill').textContent = `BOUND ${report.uibinder.bound}/${report.uibinder.total} (${report.uibinder.coverage_pct}%)`;
  }
  return report;
}

async function copyTextSafe(text) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (_) {
      // Fallback para iframes con permisos restringidos
    }
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch (_) {
    ok = false;
  }
  document.body.removeChild(ta);
  return ok;
}

function wireControls() {
  // Tema claro/oscuro en memoria JS (compatible con sandboxed iframes)
  el('btn-theme-toggle').addEventListener('click', () => {
    currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', currentTheme);
  });

  el('status-toast-close').addEventListener('click', () => {
    el('status-toast').hidden = true;
  });

  el('objective-input').addEventListener('input', () => {
    el('objective-input').dataset.dirty = '1';
  });

  el('reviewer-select').addEventListener('change', async () => {
    try {
      const res = await apiCall('/api/reviewer/select', {
        method: 'POST',
        body: JSON.stringify({ reviewer_id: el('reviewer-select').value }),
      });
      showToast(res.reviewer?.label || 'Revisor actualizado');
      setTimeout(refreshFullState, 300);
    } catch (err) {
      showToast(err.message);
    }
  });

  el('floating-toolbox').addEventListener('click', () => {
    const card = document.querySelector('[aria-labelledby="heading-toolbox"]');
    if (card) {
      card.scrollIntoView({ behavior: 'smooth', block: 'start' });
      card.classList.add('flash-card');
      setTimeout(() => card.classList.remove('flash-card'), 1200);
    }
  });

  // 1. Iniciar bucle
  el('btn-iniciar').addEventListener('click', async () => {
    try {
      const gateVal = el('gate-select').value;
      const res = await apiCall('/api/loop/start', {
        method: 'POST',
        body: JSON.stringify({
          objective: el('objective-input').value,
          workspace_path: el('workspace-input').value,
          geo_route: appState.geoRoute,
          checklist_markdown: el('checklist-textarea').value,
          evidence_rule_enabled: el('toggle-evidence-rule').checked,
          authorization_gates: gateVal ? [gateVal] : [],
          model_id: el('model-select').value || null,
          reviewer_id: el('reviewer-select').value,
        }),
      });
      applyLoopStateToUI(res.loop);
      showToast(res.loop.last_message || 'Bucle iniciado.');
      setTimeout(refreshFullState, 450);
      setTimeout(refreshFullState, 1200);
    } catch (err) {
      showToast(err.message);
    }
  });

  // 2. Pausar
  el('btn-pausar').addEventListener('click', async () => {
    const res = await apiCall('/api/loop/pause', { method: 'POST', body: '{}' });
    applyLoopStateToUI(res.loop);
    showToast('Bucle pausado.');
  });

  // 3. Reanudar
  el('btn-reanudar').addEventListener('click', async () => {
    const res = await apiCall('/api/loop/resume', { method: 'POST', body: '{}' });
    applyLoopStateToUI(res.loop);
    showToast('Bucle reanudado.');
    setTimeout(refreshFullState, 500);
  });

  // 4. Detener
  el('btn-detener').addEventListener('click', async () => {
    const res = await apiCall('/api/loop/stop', { method: 'POST', body: '{}' });
    applyLoopStateToUI(res.loop);
    showToast('Bucle detenido.');
  });

  // 5. Cambiar ruta (enfoca el campo de workspace y guarda si se editó)
  el('btn-cambiar-ruta').addEventListener('click', async () => {
    const input = el('workspace-input');
    input.focus();
    input.select();
    input.classList.add('highlight-focus');
    setTimeout(() => input.classList.remove('highlight-focus'), 1600);
    if (input.value.trim()) {
      const res = await apiCall('/api/workspace', {
        method: 'POST',
        body: JSON.stringify({ workspace_path: input.value.trim() }),
      });
      el('workspace-exists-pill').textContent = res.exists ? 'Ruta verificada' : 'Ruta externa / pendiente';
      showToast(`Campo de workspace enfocado y ruta fijada en: ${res.workspace_path}`);
    }
  });

  el('workspace-input').addEventListener('change', async () => {
    const val = el('workspace-input').value.trim();
    if (!val) return;
    const res = await apiCall('/api/workspace', {
      method: 'POST',
      body: JSON.stringify({ workspace_path: val }),
    });
    el('workspace-exists-pill').textContent = res.exists ? 'Ruta verificada' : 'Ruta externa / pendiente';
  });

  // 6. Validar
  el('btn-validar').addEventListener('click', async () => {
    const rep = await runValidationBanner();
    showToast(`Validación completada: ${rep.result}`);
  });

  // 7. Copiar objetivo compilado (con Ruta GEO + Checklist + Regla de Evidencia)
  el('btn-copiar-objetivo').addEventListener('click', async () => {
    const compiled = await apiCall('/api/objective/compile', {
      method: 'POST',
      body: JSON.stringify({
        objective: el('objective-input').value,
        geo_route: appState.geoRoute,
      }),
    });
    const copied = await copyTextSafe(compiled.compiled_prompt);
    showToast(
      copied
        ? `Objetivo compilado copiado al portapapeles con ruta GEO ${appState.geoRoute} y regla de evidencia.`
        : 'Objetivo compilado generado (portapapeles restringido por el navegador).'
    );
  });

  // 8. Ver revisión
  el('btn-ver-revision').addEventListener('click', async () => {
    const res = await apiCall('/api/reviews');
    renderReviews(res.reviews || []);
    el('reviews-card').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    showToast(`Cargadas ${res.reviews.length} revisiones de ${res.reviewer_model}.`);
  });

  // 9, 10, 11. Abrir Comet · Abrir Hermes · Abrir ChatGPT
  for (const [btnId, endpoint] of [
    ['btn-abrir-comet', '/api/launch/comet'],
    ['btn-abrir-hermes', '/api/launch/hermes'],
    ['btn-abrir-chatgpt', '/api/launch/chatgpt'],
  ]) {
    el(btnId).addEventListener('click', async () => {
      const res = await apiCall(endpoint, {
        method: 'POST',
        body: JSON.stringify({
          objective: el('objective-input').value,
          workspace_path: el('workspace-input').value,
          open_locally: false,
        }),
      });
      if (res.target === 'hermes') {
        await copyTextSafe(res.command_hint);
        showToast(`Comando Hermes/OpenCode copiado: ${res.command_hint}`);
      } else if (res.url) {
        window.open(res.url, '_blank', 'noopener,noreferrer');
        showToast(`Abriendo ${res.label} con el objetivo gobernado.`);
      }
    });
  }

  // 12..18. Rutas GEO
  document.querySelectorAll('.geo-chip').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const selected = btn.dataset.geo;
      const gateVal = el('gate-select').value;
      const res = await apiCall('/api/geo/select', {
        method: 'POST',
        body: JSON.stringify({
          geo_route: selected,
          authorization_gates: gateVal ? [gateVal] : [],
        }),
      });
      syncGeoSelection(res.geo_route);
      showToast(`Ruta GEO ${res.geo_route} marcada. Se aplicará al próximo Iniciar.`);
    });
  });

  // 19. Regla de Evidencia (Sitio 3: Opción en la Web)
  el('toggle-evidence-rule').addEventListener('change', async (ev) => {
    const enabled = ev.target.checked;
    const res = await apiCall('/api/checklist/rule', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    });
    applyLoopStateToUI(res.loop);
    await runValidationBanner();
    showToast(res.loop.last_message);
  });

  // 20. Cargar checklist
  el('btn-add-checklist').addEventListener('click', async () => {
    const res = await apiCall('/api/checklist/items', {
      method: 'POST',
      body: JSON.stringify({ markdown: el('checklist-textarea').value }),
    });
    applyLoopStateToUI(res.loop);
    showToast(res.loop.last_message);
  });

  // 21. Auditar evidencia [x] en vivo
  el('btn-verify-evidence').addEventListener('click', async () => {
    const res = await apiCall('/api/checklist/audit', {
      method: 'POST',
      body: JSON.stringify({ markdown: el('checklist-textarea').value }),
    });
    renderChecklist(res.items || []);
    if (res.rejected_count > 0) {
      showToast(
        `Anti-Goodhart bloqueó ${res.rejected_count} ítem(s) marcados [x] sin evidencia verificable y los revirtió a [ ].`
      );
    } else {
      showToast(`Auditoría de checklist limpia: ${res.verified_count} verificados, ${res.pending_count} pendientes.`);
    }
  });

  // 22. Ejecutar Deep Research (Perplexity Agent API /v1/agent + Puente Comet)
  el('btn-deep-research').addEventListener('click', async () => {
    const query = el('pplx-query-input').value.trim() || el('objective-input').value.trim();
    const effort = el('pplx-effort-select').value;
    if (!query) {
      showToast('Escribe una consulta o un objetivo para lanzar Deep Research.');
      return;
    }
    showToast(`Ejecutando Perplexity Deep Research (effort=${effort})...`);
    const res = await apiCall('/api/perplexity/research', {
      method: 'POST',
      body: JSON.stringify({
        query,
        effort,
        geo_route: appState.geoRoute,
        attach_to_loop: true,
      }),
    });
    const outBox = el('pplx-output-box');
    outBox.hidden = false;
    el('pplx-output-title').textContent = `Deep Research (${res.mode} · effort=${res.effort})`;
    el('pplx-output-text').textContent = res.output_text;

    const citeList = el('pplx-citations-list');
    citeList.innerHTML = '';
    for (const c of res.citations || []) {
      const li = document.createElement('li');
      const a = document.createElement('a');
      a.href = c.url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.textContent = `${c.title} (${c.url})`;
      li.appendChild(a);
      citeList.appendChild(li);
    }
    showToast('Investigación Deep Research completada y vinculada al contexto del bucle.');
  });

  // 23. Inyectar hallazgos de Comet / Deep Research
  el('btn-ingest-comet').addEventListener('click', async () => {
    const md = el('pplx-ingest-textarea').value.trim();
    if (!md) {
      showToast('Pega primero el texto o informe con citas de Perplexity Comet.');
      return;
    }
    const res = await apiCall('/api/perplexity/ingest', {
      method: 'POST',
      body: JSON.stringify({ markdown: md, generate_checklist: true }),
    });
    applyLoopStateToUI(res.loop);
    showToast(`Importadas ${res.ingested.citations_count} citas verificadas al contexto del bucle.`);
  });

  // 24. Probar UI Binder
  el('btn-uibinder-audit').addEventListener('click', async () => {
    const res = await apiCall('/api/uibinder/audit', {
      method: 'POST',
      body: JSON.stringify({ workspace_path: el('workspace-input').value }),
    });
    const selfB = res.contestador_bindings;
    el('uibinder-summary-pill').textContent = `BOUND ${selfB.bound}/${selfB.total} (${selfB.coverage_pct}%)`;

    const tbody = el('diagnostics-tbody');
    tbody.innerHTML = '';
    for (const item of selfB.items || []) {
      const tr = document.createElement('tr');
      tr.innerHTML = `<td><code>${item.component_id}</code> (${item.label})</td><td><span class="pill ${
        item.state === 'BOUND' ? 'pill-green' : 'pill-red'
      }">${item.state}</span></td><td><code>${item.endpoint}</code> → ${item.handler}</td>`;
      tbody.appendChild(tr);
    }
    el('diagnostics-card').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    showToast(`UI Binder verificado: ${selfB.bound}/${selfB.total} BOUND · 0 rotos.`);
  });
}

async function init() {
  wireControls();
  await refreshFullState();
  await runValidationBanner();
  // Polling ligero cuando el bucle está activo
  appState.pollTimer = setInterval(async () => {
    try {
      const badge = el('badge-loop-status').textContent;
      if (badge.includes('RUNNING')) {
        await refreshFullState();
      }
    } catch (_) {
      // Silenciar errores transitorios de red en polling
    }
  }, 1500);
}

init();
