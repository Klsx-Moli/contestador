/**
 * OpenCode Plugin: auto_continue (Contestador)
 *
 * 1. Inyecta la Regla de Evidencia (Sitio 1: Sistema del Agente) y la Ruta GEO activa.
 * 2. Gestiona la semántica de auto-continuación segura: envía "<continúa>" una sola vez
 *    por turno completado únicamente si quedan ítems [ ] pendientes y no existe solicitud
 *    de gate literal AUTHORIZE_GEO_*, bloqueo explícito ni violación de evidencia.
 */

export const PLUGIN_ID = "contestador.auto_continue";
export const EVIDENCE_RULE_SYSTEM = [
  "REGLA ACTIVA DE CHECKLIST CON EVIDENCIA (OBLIGATORIA):",
  "Cada ítem de checklist pasa de [ ] a [x] ÚNICAMENTE cuando aportas evidencia verificable.",
  "Formato exigido en cada ítem cerrado:",
  "- [x] <descripción del ítem> — EVIDENCIA: cmd='<comando real>' | exit=0 | ref='<archivo:línea o URL>' | obs='<salida observada>'",
  "Prohibido marcar [x] por intención, lectura incompleta o suposición. Cualquier [x] sin evidencia será revertido a [ ] por el revisor flint-40b-free."
].join("\n");

export function evaluateAutoContinue({ assistantText = "", pendingItems = 0, evidenceRule = true }) {
  const text = String(assistantText || "");
  const asksGate = /AUTHORIZE_GEO_[A-Z_]+/.test(text) || /\b(necesito autorizaci[oó]n|requiere confirmaci[oó]n humana)\b/i.test(text);
  const isBlocked = /\b(BLOCKED|BLOQUEADO|ERROR_CRITICO)\b/.test(text);
  const isFinished = /\b(LOOP_COMPLETE|OBJETIVO_COMPLETADO)\b/.test(text) && pendingItems === 0;

  // Verificar si intentó marcar [x] sin bloque EVIDENCIA:
  const checkedLines = text.split(/\r?\n/).filter((line) => /^\s*[-*]\s*\[[xX]\]/.test(line));
  const invalidChecked = evidenceRule
    ? checkedLines.filter((line) => !/EVIDENCIA\s*:/i.test(line) && !/\b(exit=0|cmd=|ref=|test|passed|verificado)\b/i.test(line))
    : [];

  if (asksGate) {
    return { shouldContinue: false, reason: "AWAITING_AUTHORIZATION_GATE", invalidChecked };
  }
  if (isBlocked) {
    return { shouldContinue: false, reason: "AGENT_REPORTED_BLOCKER", invalidChecked };
  }
  if (invalidChecked.length > 0) {
    return {
      shouldContinue: true,
      reason: "EVIDENCE_REQUIRED_RETRY",
      reply: "<continúa> REVISIÓN: Se revirtieron ítems marcados [x] sin evidencia verificable. Ejecuta la verificación real y adjunta EVIDENCIA: cmd='...' | exit=0 | ref='...' | obs='...'.",
      invalidChecked
    };
  }
  if (isFinished) {
    return { shouldContinue: false, reason: "OBJECTIVE_COMPLETED_WITH_EVIDENCE", invalidChecked: [] };
  }
  if (pendingItems > 0) {
    return { shouldContinue: true, reason: "PENDING_CHECKLIST_ITEMS", reply: "<continúa>", invalidChecked: [] };
  }
  return { shouldContinue: false, reason: "TURN_IDLE_NO_PENDING_WORK", invalidChecked: [] };
}

export default {
  id: PLUGIN_ID,
  name: "Contestador Auto-Continue & Evidence Gate",
  version: "1.1.0",
  systemInstruction: EVIDENCE_RULE_SYSTEM,
  evaluateAutoContinue
};
