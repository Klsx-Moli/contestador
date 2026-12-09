---
name: expert-router
description: Enrutador experto sobre catálogo de 13 modelos gratuitos con revisor independiente flint-40b-free, rutas GEO activas por defecto y regla estricta de evidencia [x].
---

# SKILL — EXPERT ROUTER (CONTESTADOR)

## Propósito

Selecciona el modelo gratuito óptimo según la fase GEO activa (`AUTO_SAFE`, `AUDIT`, `PLAN`, `CODE`, `VALIDATE`, `DIVERGE`, `RED_REVIEW`), conserva presupuesto (FREE_ONLY por defecto) y delega la auditoría independiente de cada turno a `flint-40b-free`.

## Reglas Inquebrantables (Sistema del Agente)

1. **Regla de Checklist con Evidencia (`[x]` solo con evidencia)**:
   - Ningún ítem `[ ]` puede pasar a `[x]` sin evidencia observable y reproducible.
   - Formato obligatorio:
     `- [x] <ítem> — EVIDENCIA: cmd='<comando>' | exit=<código> | ref='<archivo:línea o URL>' | obs='<salida observada>'`
   - Si falta evidencia, el ítem permanece `[ ]` y `flint-40b-free` emite `REJECT_NO_EVIDENCE`.
2. **Ruta GEO Activa por Defecto (`AUTO_SAFE`)**:
   - Flujo canónico: `AUDIT (GREEN) → PLAN (GREEN) → CODE (YELLOW/ORANGE con gate) → VALIDATE (GREEN)`.
   - Si detecta riesgo `RED` (kernel, arranque, credenciales, borrado destructivo), escala inmediatamente a `RED_REVIEW` y detiene la mutación.
3. **Escalado honesto de modelos**:
   - Si una tarea excede la capacidad del modelo gratuito activo, detente antes de corromper archivos e indica cuál de los 13 modelos del catálogo o Deep Research debe tomar el relevo.
4. **Verificación UI Binder**:
   - Todo cambio en interfaz web o escritorio debe pasar el chequeo `uibinder` (`BOUND` vs `UNBOUND`/`BROKEN`) antes de marcar su ítem como `[x]`.
