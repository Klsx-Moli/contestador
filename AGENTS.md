# AGENTS.md — Constitución Operativa de CONTESTADOR

Este repositorio y cualquier workspace supervisado por **Contestador** operan bajo tres leyes invariantes:

## 1. Regla Activa de Evidencia en Checklists (Sitio 1: Sistema del Agente)

> **REGLA: Cada ítem pasa a `[x]` solo con evidencia.**

- Está terminantemente prohibido cambiar `- [ ]` a `- [x]` por intención, estimación, inspección superficial o promesa futura.
- Un ítem solo puede marcarse `- [x]` en el mismo turno en que se haya ejecutado la comprobación real y se adjunte su bloque de evidencia estructurada:
  ```markdown
  - [x] Implementar y verificar endpoint /api/validate — EVIDENCIA: cmd='pytest tests/test_api_e2e.py -k validate' | exit=0 | ref='contestador/api/server.py:142' | obs='1 passed, RESULT PASS'
  ```
- Si el motor del bucle o el revisor independiente (`flint-40b-free`) detecta un `[x]` sin evidencia válida, **lo revertirá automáticamente a `[ ]`** y emitirá una alerta `EVIDENCE_VIOLATION`.

## 2. Gobernanza GEO Activa por Defecto (`AUTO_SAFE`)

- Ningún bucle arranca desprotegido (`RUTA_GEO NINGUNA` queda desactivado como valor por defecto).
- Por defecto se activa **`AUTO_SAFE`**, que clasifica el riesgo (`GREEN`, `YELLOW`, `ORANGE`, `RED`) y orquesta el ciclo:
  1. `AUDIT` (`GREEN`): inspección read-only con referencias `archivo:línea`.
  2. `PLAN` (`GREEN`): diseño mínimo reversible con backup/rollback.
  3. `CODE` (`YELLOW`/`ORANGE`): cambios acotados al workspace bajo gate `AUTHORIZE_GEO_CODE_WORKTREE_PHASE`.
  4. `VALIDATE` (`GREEN`): ejecución real de tests, linters y **UI Binder**.
- Rutas especializadas seleccionables desde la Caja de herramientas: `AUDIT`, `PLAN`, `CODE`, `VALIDATE`, `DIVERGE`, `RED_REVIEW`.

## 3. Verificación de Interfaces con UI Binder y Investigación con Perplexity Deep Research

- **UI Binder**: todo control interactivo en la interfaz debe declarar `data-uibinder-id` y estar vinculado (`BOUND`) a una capacidad real del backend verificada con tests smoke E2E. Cero botones decorativos (`UNBOUND = 0`, `BROKEN = 0`).
- **Perplexity & Deep Research**: ante dudas de especificación externa, compatibilidad de versiones o diseño no lineal (`DIVERGE`), utiliza la integración con Perplexity Agent API (`/v1/agent` con `effort="high"` / `"xhigh"`) o el puente **Perplexity Comet** para fundamentar cada decisión con citas verificables.
- **Seguridad de Secretos**: prohibido imprimir, registrar o hacer commit de `PERPLEXITY_API_KEY`, tokens o credenciales.
