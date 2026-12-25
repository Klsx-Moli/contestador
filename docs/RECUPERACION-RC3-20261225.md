# Contestador rc3 — Recuperación y recibos, 25/12/2026

- Baseline rc2: 7de5b8198fbf00f2b6f2c6de339c30e8a1a1293d.
- P0 reproducido: redactar el JSON ya serializado rompía escapes de texto con TOKEN="...". El estado desaparecía y una nueva inicialización podía perder identidad, presupuesto y evidencia.
- Redacción estructurada anterior a serialización; JSON inválido, no finito, claves duplicadas y formas inválidas bloquean nuevas ejecuciones. La copia dañada original no se modifica.
- Recibos de transporte confirmados guardados con clave (run_id, turn_number) antes de actualizar el estado. No se repite una acción con estado indeterminado. Un timeout de proveedor puede seguir teniendo coste sin recibo.
- Las pruebas de rc3 usan transportes fixture, salvo la prueba de aceptación real que se registra aparte. No equivalen a certificar toda aplicación ni una respuesta semántica. Los objetivos sin criterio independiente requieren revisión.
- No se cambia Hermes, no se hace push ni merge. El estado antiguo rc2 se conserva en su ubicación y copia SQLite de evidencia.

