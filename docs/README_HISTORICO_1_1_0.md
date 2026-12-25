# Contestador

**Contestador** es una cabina de control y orquestador autónomo de bucle `auto-continue` para **OpenCode** y **Hermes**, diseñada para supervisar modelos gratuitos y de investigación sin romper la semántica segura del bucle.

Integra de serie:
- **Caja de herramientas completa** (`Iniciar`, `Pausar`, `Reanudar`, `Detener`, `Cambiar ruta`, `Validar`, `Copiar objetivo`, `Ver revisión`, `Abrir Comet`, `Abrir Hermes`, `Abrir ChatGPT`).
- **Regla activa en 3 sitios (`cada ítem pasa a [x] solo con evidencia`)**: aplicada en el **Sistema del Agente**, el **Prompt del Bucle** (con reversión automática Anti-Goodhart de `[x]` a `[ ]` si falta prueba empírica) y como **Opción interactiva en la Web**.
- **Rutas GEO optimizadas y activas por defecto (`AUTO_SAFE`)**: pipeline gobernado `AUDIT → PLAN → CODE → VALIDATE`, con rutas manuales (`AUDIT`, `PLAN`, `CODE`, `VALIDATE`, `DIVERGE`, `RED_REVIEW`), vocabulario de riesgo (`GREEN`, `YELLOW`, `ORANGE`, `RED`) y escalado automático ante operaciones de sistema peligrosas.
- **Integración UI Binder (`contestador/uibinder/`)**: auditoría read-only AST (Python) + DOM/JS que verifica el contrato `24/24 BOUND` de la propia interfaz y permite a los modelos probar interfaces de cualquier workspace generando evidencia directa para cerrar ítems `[x]`.
- **Conexión nativa con Perplexity y Deep Research**:
  1. **Perplexity Agent API (`POST https://api.perplexity.ai/v1/agent`)** con soporte de niveles de esfuerzo `fast`, `low`, `medium`, `high`, `xhigh` y `ultra` (Deep Research multi-fuente con extracción estructurada de citas).
  2. **Servidor MCP local (`scripts/perplexity_mcp_server.py`)** preconfigurado en `.opencode/opencode.jsonc` para exponer las herramientas `perplexity_search` y `perplexity_deep_research` directamente dentro de OpenCode y Hermes.
  3. **Puente Perplexity Comet (`PERPLEXITY COMET ON`)** para trabajar sin coste de API abriendo consultas estructuradas en Comet o en la skill Deep Research e inyectando los hallazgos citados de vuelta al bucle.

---

## Arranque Rápido (1 Clic)

### Windows 11
Haz doble clic en **`start_contestador.bat`** (o ejecútalo desde PowerShell/CMD):
- Crea automáticamente `.venv` e instala dependencias la primera vez.
- Ejecuta la validación previa del sistema.
- Arranca el servidor local en `http://127.0.0.1:8000` y abre la cabina web.

### Linux (Arch / CachyOS / Ubuntu)
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
chmod +x start_contestador.sh run_tests.sh
./start_contestador.sh
```

---

## Configuración con Perplexity, Deep Research y OpenCode

Copia `.env.example` a `.env` (excluido de Git por `.gitignore`):

```bash
cp .env.example .env
```

Variables principales:
- `PERPLEXITY_API_KEY`: clave opcional para llamadas directas a `POST https://api.perplexity.ai/v1/agent` ([Documentación Agent API](https://docs.perplexity.ai/docs/agent-api/quickstart)). Si se deja vacía, Contestador funciona en modo gratuito **`PERPLEXITY COMET ON`**.
- `PERPLEXITY_DEFAULT_EFFORT`: `high` por defecto para Deep Research exhaustivo (`xhigh` disponible en el selector para investigación agéntica máxima; consulta [Effort Levels](https://docs.perplexity.ai/docs/agent-api/effort)).
- `OPENCODE_URL`: `http://127.0.0.1:4096` para conectar con `opencode serve` ([OpenCode Server Docs](https://opencode.ai/docs/plugins/)). Si `opencode serve` no está activo en segundo plano, Contestador emplea automáticamente su shim verificador integrado.
- `OPENAI_COMPAT_BASE_URL`: URL opcional hacia Hermes Gateway (`http://127.0.0.1:8731/v1`) u otro endpoint OpenAI-compatible para el catálogo de 13 modelos gratuitos y el revisor `flint-40b-free`.

---

## Regla de Evidencia en 3 Capas (`[x]` solo con evidencia)

Ningún modelo puede dar por cerrada una tarea marcando `- [x]` de forma cosmética:

1. **Capa 1 — Sistema del Agente**: definida en `AGENTS.md`, `.opencode/plugins/auto_continue.js` y `.opencode/skills/expert-router/SKILL.md`.
2. **Capa 2 — Prompt del Bucle + Enforcer Determinista (`contestador/checklist_evidence.py`)**: cada respuesta del modelo se analiza al terminar el turno. Para conservar `[x]`, la línea debe incluir evidencia verificable (`cmd='...'`, `exit=0`, `ref='archivo:línea'` o URL citada, `obs='...'`). Cualquier `[x]` sin evidencia es **revertido automáticamente a `[ ]`** y el revisor `flint-40b-free` emite `REJECT_NO_EVIDENCE` junto con un `<continúa>` correctivo.
3. **Capa 3 — Opción en la Web**: interruptor activo por defecto en la tarjeta **Caja de herramientas**, acompañado de un auditor interactivo de checklists en vivo.

---

## Validación y Suite de Pruebas

Ejecuta la suite completa y el validador canónico:

```bash
./run_tests.sh
# o en Windows:
run_tests.bat
```

Salida esperada del validador (`python3 scripts/validate_system.py`):

```text
SERVIDOR_OPENCODE OK · PLUGIN_AUTO_CONTINUE OK · SKILL_EXPERT_ROUTER OK · MODELOS_GRATIS 13 OK · REVISOR flint-40b-free OK · PERPLEXITY COMET ON · DEEP_RESEARCH READY · RUTA_GEO AUTO_SAFE · REGLA_EVIDENCIA ON · UI_BINDER 24/24 OK · RESULT PASS
```

---

## Arquitectura del Repositorio

- `contestador/loop_engine.py` — Máquina de estados asíncrona (`IDLE`, `RUNNING`, `PAUSED`, `STOPPED`, `COMPLETED`, `AWAITING_GATE`) con persistencia SQLite WAL y recuperación ante cierres inesperados.
- `contestador/checklist_evidence.py` — Motor de las 3 capas de la regla `[x] solo con evidencia` y reconciliador Anti-Goodhart.
- `contestador/geo_router.py` — Gobernanza GEO (`AUTO_SAFE` por defecto, `AUDIT`, `PLAN`, `CODE`, `VALIDATE`, `DIVERGE`, `RED_REVIEW`) e interceptación de riesgo `RED`.
- `contestador/reviewer.py` — Auditor independiente `flint-40b-free`.
- `contestador/uibinder/analyzer.py` — Verificador AST + DOM inspirado en `UIBINDER` para garantizar cero botones sin capacidad (`BOUND=24/24`) y auditar workspaces externos en solo lectura.
- `contestador/integrations/perplexity_client.py` — Cliente `POST /v1/agent`, niveles Deep Research e ingesta de informes citados de Comet.
- `scripts/perplexity_mcp_server.py` — Servidor MCP JSON-RPC 2.0 sobre `stdio` para OpenCode y Hermes.
- `web/` — Interfaz de control responsive con tokens tipográficos y soporte de modo claro/oscuro.
