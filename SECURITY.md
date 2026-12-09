# Política de Seguridad (SECURITY.md)

## Invariantes de Seguridad en Contestador

1. **Cero Secretos en Git o Logs**:
   - `PERPLEXITY_API_KEY`, `OPENCODE_SERVER_PASSWORD` y `OPENAI_COMPAT_API_KEY` se leen exclusivamente desde variables de entorno o `.env` local (excluido en `.gitignore`).
   - El módulo de auditoría aplica redacción automática (`redact_secrets`) sobre patrones `pplx-*`, `sk-*`, `Bearer *` y tokens de sesión antes de persistir en SQLite o mostrar trazas en la interfaz web.
2. **Gobernanza GEO Activa por Defecto (`AUTO_SAFE`)**:
   - Operaciones sobre sistema operativo, kernel, arranque (`EFI`, `GRUB`), drivers gráficos o credenciales fuera del workspace son interceptadas automáticamente y escaladas a `RED_REVIEW` (`RED`), bloqueando la ejecución.
3. **Anti-Goodhart en Checklists**:
   - Ningún agente puede cerrar un ítem `[x]` sin evidencia estructurada verificada por el enforcer determinista y el revisor `flint-40b-free`.
4. **Lanzadores Locales Seguros**:
   - Los conectores hacia Perplexity Comet, Hermes y ChatGPT construyen URLs y argumentos sin `shell=True` ni interpolación arbitraria de consola.
