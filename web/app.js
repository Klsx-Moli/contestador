const $ = (id) => document.getElementById(id)

const statusEl = $("status")
const goalInput = $("goal")
const modelIdInput = $("model-id")
const reviewerSelect = $("reviewer-model")
const logEl = $("log")
const errorEl = $("error")

let state = { status: "IDLE", goal: "" }
let geoRoute = "PLAN"
let seenTurns = new Set()
let seenReviews = new Set()
let firstLoad = true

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

  goalInput.value = loop.objective || goalInput.value
  $("goal-label").textContent = loop.objective ? `Objetivo actual: ${loop.objective.slice(0, 300)}${loop.objective.length > 300 ? "…" : ""}` : "Objetivo actual: ninguno"

  const checked = (loop.checklist || []).filter((i) => i.checked).length
  $("exec-live").textContent = `Ejecutor: ${status} · run ${loop.run_id || "—"} · ${loop.active_phase || "—"} · turno ${loop.current_turn || 0}/${loop.max_turns || 6} · evidencia ${checked}/${(loop.checklist || []).length} · ${loop.last_verdict || ""}`

  const lastReview = (data.reviews || []).find((r) => r.run_id === loop.run_id)
  $("review-live").textContent = lastReview ? `Revisor: ${lastReview.reviewer_model} · ${lastReview.verdict} · ${lastReview.summary?.slice(0, 160) || ""}` : "Revisor: sin revisión aún"
  $("review-report").textContent = lastReview ? `Última revisión: ${lastReview.summary?.slice(0, 180) || ""}` : "Última revisión: ninguna"

  if (loop.workspace_path && document.activeElement !== $("workspace")) $("workspace").value = loop.workspace_path
  if (loop.selected_model && modelIdInput.value !== loop.selected_model) {
    modelIdInput.value = loop.selected_model
    $("model-trigger").textContent = `MODELO: ${loop.selected_model}`
  }
  if (loop.reviewer_id && [...reviewerSelect.options].some((o) => o.value === loop.reviewer_id)) reviewerSelect.value = loop.reviewer_id
  if (loop.geo_route) {
    geoRoute = loop.geo_route
    $("route-label").textContent = `Ruta actual: ${geoRoute}`
    document.querySelectorAll("#route-grid button").forEach((b) => b.classList.toggle("active", b.dataset.route === geoRoute))
  }

  $("pause").disabled = status !== "RUNNING"
  $("resume").disabled = status !== "PAUSED"
  $("stop").disabled = ["IDLE", "STOPPED", "COMPLETED"].includes(status)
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

function chooseModel(value, label) {
  modelIdInput.value = value
  $("model-trigger").textContent = `MODELO: ${label}`
  $("model-picker").classList.remove("open")
}

async function loadCatalog() {
  try {
    const data = await api("/api/models/tree")
    let menu = $("model-menu")
    menu.innerHTML = ""
    const order = ["max", "xhigh", "high", "medium", "low", "minimal"]
    const addModels = (models, groupLabel) => {
      if (groupLabel) {
        const header = document.createElement("div")
        header.className = "model-tag"
        header.style.padding = "6px 10px"
        header.textContent = `[${groupLabel}]`
        menu.appendChild(header)
      }
      for (const model of models || []) {
        const item = document.createElement("div")
        item.className = "model-item"
        const label = document.createElement("button")
        label.className = "model-label"
        label.innerHTML = `<span>${model.name}</span><span class="model-tag">${model.tag || ""}</span>`
        item.appendChild(label)
        const efforts = [...(model.efforts || [])].sort((a, b) => order.indexOf(a) - order.indexOf(b))
        if (efforts.length) {
          const sub = document.createElement("div")
          sub.className = "effort-sub"
          for (const effort of efforts) {
            const option = document.createElement("button")
            option.textContent = effort
            option.addEventListener("click", (event) => {
              event.stopPropagation()
              const base = model.id.split("#")[0]
              chooseModel(`${base}#${effort}`, `${model.name} #${effort}`)
            })
            sub.appendChild(option)
          }
          item.appendChild(sub)
        } else {
          label.addEventListener("click", () => chooseModel(model.id, model.name))
        }
        menu.appendChild(item)
      }
    }

    for (const provider of data.providers || []) {
      const block = document.createElement("div")
      block.className = "model-provider"
      const heading = document.createElement("button")
      heading.className = "model-label"
      heading.textContent = `▸ ${provider.label}`
      block.appendChild(heading)

      // El submenú se cuelga del bloque; addModels escribe temporalmente en un array.
      const sub = document.createElement("div")
      sub.className = "model-sub"
      const target = menu
      menu = sub
      if (provider.kind === "research") {
        addModels(provider.groups?.chat || [], "CHAT")
        addModels(provider.groups?.deep_research || [], "DEEP RESEARCH")
      } else {
        addModels(provider.models || [], "")
      }
      menu = target
      block.appendChild(sub)
      menu.appendChild(block)
    }
    if (!modelIdInput.value && data.default) chooseModel(data.default, data.default)
  } catch (e) {
    $("model-hint").textContent = `Catálogo no disponible: ${e.message}`
  }
}

$("model-trigger").addEventListener("click", (event) => {
  event.stopPropagation()
  $("model-picker").classList.toggle("open")
})

async function loadState() {
  try {
    const data = await api("/api/state")
    if (!modelIdInput.value && data.default_model) {
      modelIdInput.value = data.default_model
      $("model-trigger").textContent = `MODELO: ${data.default_model}`
    }
    if (!reviewerSelect.dataset.loaded) {
      reviewerSelect.innerHTML = ""
      for (const [id, label] of Object.entries(data.reviewers || { "flint-40b-free": "Local determinista" })) {
        const option = document.createElement("option")
        option.value = id
        option.textContent = label
        reviewerSelect.appendChild(option)
      }
      const active = data.loop?.reviewer_id || "flint-40b-free"
      if ([...reviewerSelect.options].some((o) => o.value === active)) reviewerSelect.value = active
      reviewerSelect.dataset.loaded = "1"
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
  try {
    const result = await post("/api/loop/start", {
      objective: prefix + goal,
      workspace_path: $("workspace").value,
      geo_route: geoRoute,
      model_id: modelId,
      reviewer_id: reviewerSelect.value,
      evidence_rule_enabled: $("evidence-rule").checked,
      max_turns: 12,
      wait_for_completion: false,
    })
    addLine(`Iniciado: ${goal}`, "message")
    addLine(`Ruta ${geoRoute} · modelo ${modelId || "automático"} · revisor ${reviewerSelect.value}`, "message")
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

async function selectReviewer() {
  try {
    await post("/api/reviewer/select", { reviewer_id: reviewerSelect.value })
    $("tool-result").textContent = `Revisor: ${reviewerSelect.options[reviewerSelect.selectedIndex].text}`
  } catch (e) {
    errorEl.textContent = e.message
  }
}

$("workspace-apply").addEventListener("click", () => applyWorkspace($("workspace").value))
$("workspace-astro").addEventListener("click", () => applyWorkspace("C:\\ASTRA_WORK"))
$("workspace-here").addEventListener("click", () => applyWorkspace("C:\\Users\\KLSX\\Music\\contestador"))

$("reviewer-model").addEventListener("change", selectReviewer)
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

const floating = document.createElement("button")
floating.className = "floating-toolbox"
floating.textContent = "🧰 Herramientas"
floating.addEventListener("click", () => document.querySelector(".tool-grid")?.scrollIntoView({ behavior: "smooth", block: "start" }))
document.body.appendChild(floating)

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

loadCatalog()
loadState()
setInterval(loadState, 2000)
