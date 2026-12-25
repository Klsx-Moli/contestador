const $ = (id) => document.getElementById(id)

const statusEl = $("status")
const goalInput = $("goal")
const modelIdInput = $("model-id")
const reviewerIdInput = $("reviewer-id")
const reviewRoleSelect = $("review-role")
const logEl = $("log")
const errorEl = $("error")

let state = { status: "IDLE", goal: "" }
let geoRoute = "PLAN"
let seenTurns = new Set()
let seenReviews = new Set()
let seenLive = new Set()
let firstLoad = true
let draftGoalDirty = false
let draftWorkspaceDirty = false
const COMMANDCODE_MODEL = "commandcode/deepseek/deepseek-v4.1-flash"
goalInput.addEventListener("input", () => { draftGoalDirty = true })
$("workspace").addEventListener("input", () => { draftWorkspaceDirty = true })

const STATUS_LABEL = {
  IDLE: "Detenido",
  RUNNING: "Trabajando solo",
  PAUSED: "Pausado",
  STOPPED: "Detenido",
  COMPLETED: "Completado",
  AWAITING_GATE: "Esperando permiso",
}

function addLine(text, kind = "event") {
  const div = document.createElement("div")
  div.className = `line ${kind}`
  div.textContent = `[${new Date().toLocaleTimeString()}] ${text}`
  logEl.appendChild(div)
  logEl.scrollTop = logEl.scrollHeight
  while (logEl.childElementCount > 300) logEl.removeChild(logEl.firstChild)
}

const reviewLogEl = $("review-log")
const seenReviewFeed = new Set()

function addReviewLine(text) {
  const div = document.createElement("div")
  div.className = "line review"
  div.textContent = `[${new Date().toLocaleTimeString()}] ${text}`
  reviewLogEl.appendChild(div)
  reviewLogEl.scrollTop = reviewLogEl.scrollHeight
  while (reviewLogEl.childElementCount > 300) reviewLogEl.removeChild(reviewLogEl.firstChild)
}

async function loadReviewFeed() {
  try {
    const run = state.run_id || ""
    const query = run ? `?run_id=${encodeURIComponent(run)}` : ""
    const data = await api(`/api/reviews${query}`)
    for (const review of data.reviews || []) {
      if (seenReviewFeed.has(`r-${review.id}`)) continue
      seenReviewFeed.add(`r-${review.id}`)
      const text = `${review.reviewer_model} · ${review.verdict} · ${review.summary || ""}`
      addReviewLine(text.slice(0, 400))
    }
    for (const event of data.heartbeats || []) {
      if (seenReviewFeed.has(`h-${event.id}`)) continue
      seenReviewFeed.add(`h-${event.id}`)
      addReviewLine(`HEARTBEAT: ${event.message || ""}`)
    }
  } catch {
    // El feed del revisor aún no está listo.
  }
}

function modelRef(model) {
  const map = {
    "openrouter-free": "openrouter",
    "opencode-free": "opencode",
    "nous-free": "opencode-go",
    "commandcode-free": "commandcode",
    "commandcode-cheap": "commandcode",
  }
  const provider = map[model.provider] || "opencode"
  return `${provider}/${model.id}#max`
}

async function api(path, options) {
  const response = await fetch(path, options)
  const data = await response.json()
  if (!response.ok || data.error) throw new Error(data.error || `Error ${response.status}`)
  return data
}

function post(path, payload = {}) {
  return api(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })
}

function renderState(data) {
  const loop = data.loop || data
  state = loop
  const status = loop.status || "IDLE"
  statusEl.className = `badge ${status === "RUNNING" || status === "COMPLETED" ? "running" : status === "PAUSED" || status === "AWAITING_GATE" ? "paused" : "idle"}`
  statusEl.textContent = STATUS_LABEL[status] || status

  const playButton = $("floating-play")
  const running = status === "RUNNING"
  playButton.textContent = running ? "⏸" : "▶"
  playButton.classList.toggle("running", running)

  if (!draftGoalDirty && document.activeElement !== goalInput) goalInput.value = loop.objective || goalInput.value
  $("goal-label").textContent = loop.objective ? `Objetivo actual: ${loop.objective.slice(0, 300)}${loop.objective.length > 300 ? "…" : ""}` : "Objetivo actual: ninguno"

  const checked = (loop.checklist || []).filter((i) => i.checked).length
  $("exec-live").textContent = `Ejecutor: ${status} · run ${loop.run_id || "—"} · ${loop.active_phase || "—"} · turno ${loop.current_turn || 0}/${loop.max_turns || 6} · evidencia ${checked}/${(loop.checklist || []).length} · ${loop.last_verdict || ""}`

  if (loop.paid_budget_usd != null) $("exec-live").textContent += ` · coste registrado $${Number(loop.reported_cost_total_usd || 0).toFixed(4)} / umbral $${loop.paid_budget_usd} (no tope de factura)`
  if (loop.last_verdict === "RECOVERY_REQUIRED") $("exec-live").textContent += " · posible coste pendiente de reconciliar"
  if (loop.last_verdict === "STATE_CORRUPT") $("exec-live").textContent = "RECOVERY_REQUIRED: estado corrupto; coste desconocido. No se ejecutarán nuevos turnos."
  const lastReview = (data.reviews || []).find((r) => r.run_id === loop.run_id)
  $("review-live").textContent = lastReview ? `Revisor: ${lastReview.reviewer_model} · ${lastReview.verdict} · ${lastReview.summary?.slice(0, 160) || ""}` : "Revisor: sin revisión aún"
  $("review-report").textContent = lastReview ? `Última revisión: ${lastReview.summary?.slice(0, 180) || ""}` : "Última revisión: ninguna"

  if (!draftWorkspaceDirty && loop.workspace_path && document.activeElement !== $("workspace")) $("workspace").value = loop.workspace_path
  // No pisar una selección recién hecha por el usuario mientras se guarda en el servidor.
  if (loop.selected_model && Date.now() - localModelAt > 5000 && modelIdInput.value !== loop.selected_model) {
    setModelDisplay(loop.selected_model, loop.selected_model)
  }
  if (loop.reviewer_id && Date.now() - localReviewerAt > 5000 && reviewerIdInput.value !== loop.reviewer_id) {
    setReviewerDisplay("independent-checks", "Pruebas independientes")
  }
  if (loop.review_role && [...reviewRoleSelect.options].some((o) => o.value === loop.review_role)) reviewRoleSelect.value = loop.review_role
  if (loop.geo_route) {
    geoRoute = loop.geo_route
    $("route-label").textContent = `Ruta actual: ${geoRoute}`
    document.querySelectorAll("#route-grid button").forEach((b) => b.classList.toggle("active", b.dataset.route === geoRoute))
  }

  playButton.disabled = status === "RECOVERY_REQUIRED"
  $("start").disabled = status === "RECOVERY_REQUIRED"
  $("pause").disabled = status !== "RUNNING"
  $("resume").disabled = status !== "PAUSED" || ["RECOVERY_REQUIRED","NO_PROGRESS","MAX_TURNS_REACHED","ACCEPTANCE_REVIEW_REQUIRED","COST_LIMIT_REACHED"].includes(loop.last_verdict)
  $("reconcile-run").hidden = loop.last_verdict !== "RECOVERY_REQUIRED"
  $("stop").disabled = ["IDLE", "STOPPED", "COMPLETED", "RECOVERY_REQUIRED"].includes(status)
}

function renderNewActivity(data) {
  const turns = [...(data.turns || [])].reverse()
  for (const turn of turns) {
    if (seenTurns.has(turn.id)) continue
    seenTurns.add(turn.id)
    if (firstLoad) continue
    addLine(`turno ${turn.turn_number} · ${turn.model_used} · ${turn.geo_route}/${turn.geo_phase}`, "message")
    const reply = (turn.assistant_reply || "").trim()
    if (reply) addLine(reply.slice(0, 500), "message")
  }
  const reviews = [...(data.reviews || [])].reverse()
  for (const review of reviews) {
    if (seenReviews.has(review.id)) continue
    seenReviews.add(review.id)
    if (firstLoad) continue
    addLine(`revisión ${review.reviewer_model}: ${review.verdict} · ${review.summary?.slice(0, 220) || ""}`, "message")
  }
  firstLoad = false
}

let localModelAt = 0
let localReviewerAt = 0

function setModelDisplay(value, label) {
  modelIdInput.value = value
  $("model-trigger").textContent = `MODELO: ${label || value}`
  $("paid-budget-panel").hidden = value !== COMMANDCODE_MODEL
}

function setReviewerDisplay(value, label) {
  reviewerIdInput.value = value
  $("reviewer-trigger").textContent = `REVISOR: ${label || value}`
}

function closeMenus() {
  document.querySelectorAll(".model-picker.open").forEach((picker) => picker.classList.remove("open"))
}

function openPicker(picker) {
  closeMenus()
  picker.classList.add("open")
  const menu = picker.querySelector(".model-menu")
  const rect = picker.getBoundingClientRect()
  const spaceBelow = window.innerHeight - rect.bottom - 12
  const spaceAbove = rect.top - 12
  if (spaceBelow < 260 && spaceAbove > spaceBelow) {
    picker.classList.add("drop-up")
    menu.style.maxHeight = `${Math.max(200, Math.min(spaceAbove, window.innerHeight * 0.85))}px`
  } else {
    picker.classList.remove("drop-up")
    menu.style.maxHeight = `${Math.max(200, Math.min(spaceBelow, window.innerHeight * 0.85))}px`
  }
}

function chooseModel(value, label) {
  setModelDisplay(value, label)
  closeMenus()
  localModelAt = Date.now()
  post("/api/model/select", { model_id: value })
    .then((data) => addLine(`Modelo guardado: ${value}${data.switched ? " (aplicado a la sesión)" : ""}`, "message"))
    .catch((e) => { errorEl.textContent = e.message })
}

async function loadCatalog() {
  try {
    const data = await api("/api/models/tree")
    const order = ["max", "xhigh", "high", "medium", "low", "minimal"]

    function buildPicker(menuId, onChoose) {
      const root = $(menuId)
      root.innerHTML = ""
      const fold = (elements, keep) => {
        elements.forEach((el) => { if (el !== keep) el.classList.remove("open") })
      }
      const addModels = (models, groupLabel, target) => {
        if (groupLabel) {
          const header = document.createElement("div")
          header.className = "model-tag"
          header.style.padding = "6px 10px"
          header.textContent = `[${groupLabel}]`
          target.appendChild(header)
        }
        for (const model of models || []) {
          const item = document.createElement("div")
          item.className = "model-item"
          const label = document.createElement("button")
          label.type = "button"
          label.className = "model-label"
          label.textContent = model.name + " " + (model.tag || "")
          item.appendChild(label)
          const efforts = [...(model.efforts || [])].sort((a, b) => order.indexOf(a) - order.indexOf(b))
          if (efforts.length) {
            const sub = document.createElement("div")
            sub.className = "effort-sub"
            for (const effort of efforts) {
              const option = document.createElement("button")
              option.type = "button"
              option.textContent = effort
              option.addEventListener("click", (event) => {
                event.stopPropagation()
                const base = model.id.split("#")[0]
                onChoose(`${base}#${effort}`, `${model.name} #${effort}`)
              })
              sub.appendChild(option)
            }
            item.appendChild(sub)
            label.addEventListener("click", (event) => {
              event.stopPropagation()
              fold(root.querySelectorAll(".model-item.open"), item)
              item.classList.toggle("open")
            })
          } else {
            label.addEventListener("click", (event) => {
              event.stopPropagation()
              onChoose(model.id, model.name)
            })
          }
          target.appendChild(item)
        }
      }

      for (const provider of data.providers || []) {
        const block = document.createElement("div")
        block.className = "model-provider"
        const heading = document.createElement("button")
        heading.type = "button"
        heading.className = "model-label"
        heading.innerHTML = `<span class="caret">▸</span> <span>${provider.label}</span>`
        block.appendChild(heading)
        const sub = document.createElement("div")
        sub.className = "model-sub"
        if (provider.kind === "research") {
          addModels(provider.groups?.chat || [], "CHAT", sub)
          addModels(provider.groups?.deep_research || [], "DEEP RESEARCH", sub)
        } else {
          addModels(provider.models || [], "", sub)
        }
        block.appendChild(sub)
        heading.addEventListener("click", (event) => {
          event.stopPropagation()
          fold(root.querySelectorAll(".model-provider.open"), block)
          block.classList.toggle("open")
        })
        root.appendChild(block)
      }
    }

    buildPicker("model-menu", chooseModel)
    setReviewerDisplay("independent-checks", "Pruebas independientes")
    $("reviewer-trigger").disabled = true
    if (!$("reviewer-menu").childElementCount) {
      await renderReviewerFallback()
    }
    if (!modelIdInput.value && data.default) chooseModel(data.default, data.default)
    setReviewerDisplay("independent-checks", "Pruebas independientes")
  } catch (e) {
    $("model-hint").textContent = `Catálogo no disponible: ${e.message}`
    await renderReviewerFallback()
  }
}

async function renderReviewerFallback(reviewers) {
  const menu = $("reviewer-menu")
  if (!menu || menu.childElementCount) return
  let list = reviewers
  if (!list || !Object.keys(list).length) {
    try {
      const st = await api("/api/state")
      list = st.reviewers
    } catch {
      // Sin servidor: queda el revisor local por defecto.
    }
  }
  list = list && Object.keys(list).length ? list : { "flint-40b-free": "Local determinista (Anti-Goodhart)" }
  for (const [id, label] of Object.entries(list)) {
    const item = document.createElement("div")
    item.className = "model-provider"
    const button = document.createElement("button")
    button.type = "button"
    button.className = "model-label"
    button.textContent = label
    button.addEventListener("click", (event) => {
      event.stopPropagation()
      selectReviewer(id, label)
    })
    item.appendChild(button)
    menu.appendChild(item)
  }
}

function modelRefId(model, effort) {
  const prefix = {
    "opencode-free": "opencode",
    "openrouter-free": "openrouter",
    "nous-free": "opencode-go",
    "commandcode-free": "commandcode",
    "commandcode-cheap": "commandcode",
  }[model.provider] || "opencode"
  const base = `${prefix}/${model.id}`
  return effort ? `${base}#${effort}` : base
}

function renderModelFallback(models, defaultModel) {
  const menu = $("model-menu")
  if (!menu || menu.childElementCount || !(models || []).length) return
  const order = ["max", "xhigh", "high", "medium", "low", "minimal"]
  const block = document.createElement("div")
  block.className = "model-provider open"
  const heading = document.createElement("button")
  heading.type = "button"
  heading.className = "model-label"
  heading.innerHTML = `<span class="caret">▸</span> <span>Catálogo local</span>`
  const sub = document.createElement("div")
  sub.className = "model-sub"
  for (const model of models) {
    const efforts = [...(model.variants || (model.effort ? [model.effort] : []))].sort(
      (a, b) => order.indexOf(a) - order.indexOf(b)
    )
    const item = document.createElement("div")
    item.className = "model-item"
    const label = document.createElement("button")
    label.type = "button"
    label.className = "model-label"
          label.textContent = model.name + " " + (model.tag || "")
    item.appendChild(label)
    if (efforts.length) {
      const effortsBox = document.createElement("div")
      effortsBox.className = "effort-sub"
      for (const effort of efforts) {
        const option = document.createElement("button")
        option.type = "button"
        option.textContent = effort
        option.addEventListener("click", (event) => {
          event.stopPropagation()
          chooseModel(modelRefId(model, effort), `${model.name || model.id} #${effort}`)
        })
        effortsBox.appendChild(option)
      }
      item.appendChild(effortsBox)
      label.addEventListener("click", (event) => {
        event.stopPropagation()
        sub.querySelectorAll(".model-item.open").forEach((el) => { if (el !== item) el.classList.remove("open") })
        item.classList.toggle("open")
      })
    } else {
      label.addEventListener("click", (event) => {
        event.stopPropagation()
        chooseModel(modelRefId(model), model.name || model.id)
      })
    }
    sub.appendChild(item)
  }
  heading.addEventListener("click", (event) => {
    event.stopPropagation()
    block.classList.toggle("open")
  })
  block.appendChild(heading)
  block.appendChild(sub)
  menu.appendChild(block)
  if (!modelIdInput.value && defaultModel) setModelDisplay(defaultModel, defaultModel)
}

async function bootstrapPickers() {
  try {
    const st = await api("/api/state")
    renderModelFallback(st.free_models || [], st.default_model)
    await renderReviewerFallback(st.reviewers)
    if (!reviewerIdInput.value) {
      const id = st.reviewer?.id || "flint-40b-free"
      setReviewerDisplay(id, (st.reviewers || {})[id] || id)
    }
  } catch {
    // El catálogo completo llegará por /api/models/tree.
  }
}

$("model-trigger").addEventListener("click", (event) => {
  event.stopPropagation()
  const picker = $("model-picker")
  if (picker.classList.contains("open")) closeMenus()
  else openPicker(picker)
})

document.addEventListener("click", (event) => {
  if (!event.target.closest(".model-picker")) closeMenus()
})

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") closeMenus()
})

async function loadState() {
  try {
    const data = await api("/api/state")
    if (!modelIdInput.value && data.default_model) {
      setModelDisplay(data.default_model, data.default_model)
    }
    if (!reviewRoleSelect.dataset.loaded) {
      reviewRoleSelect.innerHTML = ""
      for (const [id, label] of Object.entries(data.review_roles || { general: "General" })) {
        const option = document.createElement("option")
        option.value = id
        option.textContent = `${id} — ${label}`
        reviewRoleSelect.appendChild(option)
      }
      reviewRoleSelect.value = data.loop?.review_role || "general"
      reviewRoleSelect.dataset.loaded = "1"
    }
    renderState(data)
    renderNewActivity(data)
  } catch (e) {
    errorEl.textContent = e.message
  }
}

async function start() {
  errorEl.textContent = ""
  const goal = goalInput.value.trim()
  if (!goal) {
    errorEl.textContent = "Escribe un objetivo antes de hacer clic en Iniciar."
    return
  }
  const prefix = $("expert-router").checked ? "Aplica el protocolo expert-technique-router (U01–U24).\n\n" : ""
  let modelId = modelIdInput.value || null
  if (modelId && !$("reasoning").checked) modelId = modelId.replace(/#max$/, "")
  const paidBudget = modelId === COMMANDCODE_MODEL ? Number($("paid-budget").value) : null
  if (modelId === COMMANDCODE_MODEL && (!Number.isFinite(paidBudget) || paidBudget <= 0 || paidBudget > 1)) {
    errorEl.textContent = "Introduce un umbral USD explícito para CommandCode (0 < umbral <= 1)."
    return
  }
  try {
    const result = await post("/api/loop/start", {
      objective: prefix + goal,
      workspace_path: $("workspace").value,
      geo_route: geoRoute,
      model_id: modelId,
      reviewer_id: reviewerIdInput.value,
      review_role: reviewRoleSelect.value,
      evidence_rule_enabled: $("evidence-rule").checked,
      max_turns: Number($("turn-budget")?.value || 20),
      paid_budget_usd: paidBudget,
      checklist_markdown: $("extra-input")?.value || undefined,
      wait_for_completion: false,
    })
    if (result.loop?.status === "RUNNING" || result.loop?.status === "COMPLETED") { draftGoalDirty = false; draftWorkspaceDirty = false; $("paid-budget").value = "" }
    addLine("Estado: " + result.loop?.status + " - " + (result.loop?.last_message || ""), "message")
    addLine(`Ruta ${geoRoute} · modelo ${modelId || "automático"} · revisor ${reviewerIdInput.value} (${reviewRoleSelect.value})`, "message")
    renderState(result)
    setTimeout(loadState, 400)
  } catch (e) {
    errorEl.textContent = e.message
  }
}

async function action(name, label) {
  errorEl.textContent = ""
  try {
    await post(`/api/loop/${name}`)
    addLine(label)
    await loadState()
  } catch (e) {
    errorEl.textContent = e.message
  }
}

async function applyWorkspace(value) {
  const result = $("workspace-result")
  try {
    const data = await post("/api/workspace", { workspace_path: value })
    $("workspace").value = data.workspace_path
    result.textContent = `Ruta aplicada: ${data.workspace_path}`
    await loadState()
  } catch (e) {
    result.textContent = e.message
  }
}

async function selectRoute(route) {
  try {
    await post("/api/geo/select", { geo_route: route })
    geoRoute = route
    $("route-label").textContent = `Ruta actual: ${route}`
    document.querySelectorAll("#route-grid button").forEach((b) => b.classList.toggle("active", b.dataset.route === route))
    $("tool-result").textContent = `Ruta GEO seleccionada: ${route}`
  } catch (e) {
    errorEl.textContent = e.message
  }
}

async function selectReviewer(value, label, silent = false) {
  if (value) {
    setReviewerDisplay(value, label)
    closeMenus()
    localReviewerAt = Date.now()
  }
  if (silent) return
  try {
    await post("/api/reviewer/select", {
      reviewer_id: reviewerIdInput.value,
      review_role: reviewRoleSelect.value,
    })
    $("tool-result").textContent = `Revisor: ${reviewerIdInput.value} · rol ${reviewRoleSelect.value}`
  } catch (e) {
    errorEl.textContent = e.message
  }
}

$("workspace-apply").addEventListener("click", () => applyWorkspace($("workspace").value))
$("workspace-astro").addEventListener("click", () => applyWorkspace("C:\\ASTRA_WORK"))
$("workspace-here").addEventListener("click", () => applyWorkspace("C:\\Users\\KLSX\\Music\\contestador"))

$("reviewer-trigger").addEventListener("click", (event) => {
  event.stopPropagation()
  const picker = $("reviewer-picker")
  if (picker.classList.contains("open")) closeMenus()
  else openPicker(picker)
})
reviewRoleSelect.addEventListener("change", () => selectReviewer())
$("start").addEventListener("click", start)
$("pause").addEventListener("click", () => action("pause", "Pausado"))
$("resume").addEventListener("click", () => action("resume", "Reanudado"))
$("stop").addEventListener("click", () => action("stop", "Detenido"))

const toolResult = $("tool-result")
const toolMsg = (text) => { toolResult.textContent = text }

$("tool-start").addEventListener("click", start)
$("tool-pause").addEventListener("click", () => action("pause", "Pausado desde la caja de herramientas"))
$("tool-resume").addEventListener("click", () => action("resume", "Reanudado desde la caja de herramientas"))
$("tool-stop").addEventListener("click", () => action("stop", "Detenido desde la caja de herramientas"))
$("tool-route").addEventListener("click", () => $("workspace").focus())

$("tool-validate").addEventListener("click", async () => {
  toolMsg("Validando…")
  try {
    const data = await post("/api/validate", {})
    const lines = data.lines || [data.summary_line || "sin resultado"]
    toolMsg(lines.join(" · "))
    lines.forEach((line) => addLine(line))
  } catch (e) {
    toolMsg(`Error al validar: ${e.message}`)
  }
})

$("tool-copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(goalInput.value)
    toolMsg("Objetivo copiado al portapapeles.")
  } catch {
    goalInput.select()
    document.execCommand("copy")
    toolMsg("Objetivo copiado al portapapeles.")
  }
})

$("tool-review").addEventListener("click", () => {
  const text = $("review-report").textContent
  toolMsg(text && text !== "Última revisión: ninguna" ? text : "Todavía no hay revisión.")
})

async function openTarget(target) {
  try {
    const data = await post(`/api/launch/${target}`, {
      objective: goalInput.value,
      workspace_path: $("workspace").value,
      open_locally: true,
    })
    if (data.url) window.open(data.url, "_blank", "noopener")
    toolMsg(data.command_hint || `${target} abierto.`)
  } catch (e) {
    toolMsg(`No se pudo abrir ${target}: ${e.message}`)
  }
}

$("tool-comet").addEventListener("click", () => openTarget("comet"))
$("tool-hermes").addEventListener("click", () => openTarget("hermes"))
$("tool-chatgpt").addEventListener("click", () => openTarget("chatgpt"))

document.querySelectorAll("#route-grid button").forEach((button) => {
  button.addEventListener("click", () => selectRoute(button.dataset.route))
})

$("review-toggle").addEventListener("click", () => {
  const grid = $("progress-grid")
  const col = $("review-col")
  const split = grid.classList.toggle("split")
  col.hidden = !split
  if (split) {
    addReviewLine(`Revisor activo: ${reviewerIdInput.value} · rol ${reviewRoleSelect.value}`)
    loadReviewFeed()
  }
})

$("review-max").addEventListener("click", () => {
  $("progress-grid").classList.add("max-review")
})

$("review-back").addEventListener("click", () => {
  const grid = $("progress-grid")
  grid.classList.remove("max-review", "split")
  $("review-col").hidden = true
})

$("floating-toolbox").addEventListener("click", () => document.querySelector(".tool-grid")?.scrollIntoView({ behavior: "smooth", block: "start" }))

$("floating-play").addEventListener("click", () => {
  const status = state.status || "IDLE"
  if (status === "RUNNING") {
    action("pause", "Pausado desde el control flotante")
  } else if (status === "PAUSED") {
    action("resume", "Reanudado desde el control flotante")
  } else {
    start()
  }
})

$("floating-stop").addEventListener("click", () => action("stop", "Detenido desde el control flotante"))

$("btn-add-checklist").addEventListener("click", async () => {
  try {
    const data = await post("/api/checklist/items", { markdown: $("extra-input").value })
    $("extra-result").textContent = `Checklist cargada: ${(data.checklist || []).length} ítems.`
    await loadState()
  } catch (e) { $("extra-result").textContent = e.message }
})

$("btn-verify-evidence").addEventListener("click", async () => {
  try {
    const data = await post("/api/checklist/audit", { markdown: $("extra-input").value || "" })
    $("extra-result").textContent = `verificados=${data.verified_count} pendientes=${data.pending_count} rechazados=${data.rejected_count}`
  } catch (e) { $("extra-result").textContent = e.message }
})

$("btn-deep-research").addEventListener("click", async () => {
  try {
    const data = await post("/api/perplexity/research", {
      query: $("extra-input").value || goalInput.value,
      effort: "high",
      geo_route: geoRoute,
      attach_to_loop: true,
    })
    $("extra-result").textContent = `Deep Research: ${data.status || "listo"}.`
  } catch (e) { $("extra-result").textContent = e.message }
})

$("btn-ingest-comet").addEventListener("click", async () => {
  try {
    const data = await post("/api/perplexity/ingest", {
      markdown: $("extra-input").value,
      generate_checklist: true,
    })
    $("extra-result").textContent = `Informe ingerido. Citas: ${(data.citations || []).length}.`
    await loadState()
  } catch (e) { $("extra-result").textContent = e.message }
})

$("btn-uibinder-audit").addEventListener("click", async () => {
  try {
    const data = await post("/api/uibinder/audit", { workspace_path: $("workspace").value })
    $("extra-result").textContent = `UI Binder: ${data.bound || 0}/${data.total || 0} · ${data.ok ? "OK" : "FAIL"}`
  } catch (e) { $("extra-result").textContent = e.message }
})

async function loadLive() {
  try {
    const data = await api("/api/live")
    for (const message of data.messages || []) {
      if (seenLive.has(message.id)) continue
      seenLive.add(message.id)
      if (firstLoad) continue
      const text = message.text?.trim()
      const tools = (message.tools || []).slice(0, 6).join(", ")
      addLine(text ? text.slice(0, 600) : `⚙ herramientas: ${tools || "ejecutando"}`, "message")
    }
  } catch {
    // El feed still no está listo.
  }
}

bootstrapPickers()
loadCatalog()
loadState()
loadLive()
setInterval(() => { loadState(); loadLive(); loadReviewFeed() }, 2000)

$("reconcile-run").addEventListener("click", async () => {
  if (!confirm("Confirma que has inspeccionado el proyecto y que no queda un agente anterior trabajando. No se repetira automaticamente el turno dudoso.")) return;
  try { const r = await post("/api/loop/reconcile", {confirmation:"RECONCILED_WORKSPACE"}); renderState(r); }
  catch(e) { errorEl.textContent=e.message; }
});
$("evidence-rule").checked = true;
$("evidence-rule").disabled = true;
reviewRoleSelect.disabled = true;
