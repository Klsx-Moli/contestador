---
name: perplexity-deep-research
description: Integración directa con Perplexity Agent API (/v1/agent, niveles de esfuerzo medium/high/xhigh) y puente Perplexity Comet para investigación profunda con citas verificables.
---

# SKILL — PERPLEXITY & DEEP RESEARCH

## Cuándo activar

- Cuando una fase `AUDIT`, `PLAN`, `DIVERGE` o `RED_REVIEW` requiera fuentes primarias actualizadas, documentación oficial de APIs, comparativa de arquitecturas o verificación externa.
- Cuando un ítem de checklist exija evidencia documental citada con URLs reales.

## Modos de Conexión en Contestador

1. **Perplexity Agent API (`POST https://api.perplexity.ai/v1/agent`)**:
   - Búsqueda rápida fundamentada: `effort="fast"` o `effort="low"`.
   - **Deep Research estándar**: `effort="medium"` o `effort="high"` (sustituye y supera al legado `sonar-deep-research`).
   - **Deep Research agéntico máximo**: `effort="xhigh"` o `effort="ultra"` (ejecución multi-ronda exhaustiva con citas inline).
2. **Servidor MCP local (`scripts/perplexity_mcp_server.py`)**:
   - Herramientas expuestas a OpenCode/Hermes: `perplexity_search` y `perplexity_deep_research`.
3. **Puente Perplexity Comet (`PERPLEXITY COMET ON`)**:
   - Funciona sin coste de API abriendo la consulta estructurada en el navegador local Comet o en la skill Deep Research de Perplexity Computer e inyectando los hallazgos citados de vuelta al bucle.
