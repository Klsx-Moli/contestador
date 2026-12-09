---
name: expert-router
description: Enrutador experto Hermes/OpenCode sobre 13 modelos gratuitos, revisor flint-40b-free, rutas GEO activas por defecto y regla de evidencia verificable para checklists.
---

# SKILL — EXPERT ROUTER (HERMES & CONTESTADOR)

## Contrato Operativo

1. Usa directamente el modelo gratuito asignado para la fase actual sin lanzar subagentes de pago no autorizados.
2. **Regla activa de evidencia**: cada ítem de checklist pasa a `[x]` **solo con evidencia verificable** (`cmd`, `exit=0`, `ref=archivo:línea`, `obs=salida`).
3. **Ruta GEO por defecto (`AUTO_SAFE`)**: ejecuta `AUDIT → PLAN → CODE → VALIDATE`; exige gate literal `AUTHORIZE_GEO_*` cuando el alcance lo requiera.
4. **Revisor**: `flint-40b-free` audita cada cierre de turno y rechaza cualquier `[x]` cosmético o sin prueba empírica.
5. **Apoyo externo**: ante incertidumbre factual, APIs externas o estado del arte, invoca `perplexity-deep-research` o solicita apertura en Perplexity Comet.
