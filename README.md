# Contestador — autonomía verificable (1.2.0rc3, candidata de release, diciembre 2026)

**Arranque:** doble clic en `Iniciar Autopilot.bat` o `start_contestador.bat`. En Windows el lanzador comprueba la identidad de la instalación y versión, reutiliza un servidor correcto o inicia uno en segundo plano, y abre http://127.0.0.1:8000. Para comprobación sin abrir navegador: `start_contestador.bat -NoBrowser` o `pwsh -File scripts/Start-Contestador.ps1 -SoloVerificar`. No programa ejecuciones por horas: el proceso mantiene su bucle hasta cumplir el contrato o alcanzar una parada explícita.

**Uso:** selecciona la raíz de un proyecto, escribe el objetivo, elige un modelo OpenCode gratuito detectado, define el límite de turnos y aporta criterios medibles en el campo checklist. Para un proyecto Python, ejemplo:

```markdown
- [ ] Crear el módulo requerido ::file=src/modulo.py
- [ ] Cumplir la prueba de aceptación independiente ::pytest=tests/test_aceptacion.py
```

La ruta es relativa al proyecto. La prueba pytest debe existir antes del inicio (archivo o carpeta con hasta 50 tests); el motor congela su SHA y archivos de prueba/configuración relacionados, ejecuta pytest directamente sin shell y sin plugins automáticos, exige casos ejecutados sin fallos, errores ni skips. No admite nuevos tests del agente como evidencia independiente. Si solo das el objetivo, el motor audita, planifica, implementa y valida; descubre las pruebas Python existentes cuando sea posible. Conserva el candidato, pero pausa para revisión si el objetivo no tiene criterios independientes mapeados; para un objetivo con archivos pero sin prueba independiente, no declara el producto completo. El resultado solo certifica los checks explícitos, no validez universal.

Los repositorios Git limpios se trabajan en un worktree y rama local separados, fijados al HEAD inicial; el original no se modifica ni se publica. Una carpeta no Git se trabaja en la ruta explícitamente seleccionada. No se toca la raíz del sistema, HOME ni el propio controlador. Cada turno se reserva antes de invocar el ejecutor; un fallo o corte durante un turno queda incierto y se reconcilia antes de reintentar. No se amplía el presupuesto automáticamente. Cerrar el proceso o apagar el PC detiene la ejecución; no se promete recuperación de acciones remotas ambiguas.

OpenCode 2.6.7 se invoca por CLI privada por turno, conservando resultados y verificaciones entre turnos. FREE_STRICT es el modo predeterminado por catálogo observado, con recibo cero y sin fallback de pago. Solo se admite el modelo exacto CommandCode DeepSeek V4.1 Flash con umbral explícito de coste registrado por ejecución; no es un límite duro de factura. Los recibos confirmados se conservan antes de actualizar el estado. Un estado corrupto se bloquea, nunca se sustituye por IDLE. Si el binario no está en PATH, configura CONTESTADOR_OPENCODE_EXE o coloca el binario verificado en runtime/opencode. Hermes y Perplexity no forman parte del recorrido autónomo actual.

El agente puede leer y editar en fase CODE únicamente en el workspace seleccionado, con políticas de OpenCode que deniegan shell, red, plugins, MCP, subagentes, rutas externas y archivos protegidos. No es un aislamiento de sistema operativo. Las pruebas Python son código ejecutable local: utiliza proyectos y tests de confianza. No iniciar con repositorios no confiables ni con datos sensibles. No se publican ni fusionan cambios.

**Estado:** PRECHECK_READY no implica inferencia ni aceptación. PASS_COMPLETE significa todos los requisitos verificables del contrato satisfechos, incluida una prueba independiente congelada. RECOVERY_REQUIRED implica incertidumbre, no éxito. Se puede inspeccionar la carpeta de trabajo desde el estado de la sesión. La revisión de productos completos, pruebas específicas de otros lenguajes y Hermes quedan fuera del contrato actual. El arranque Python usa el entorno local de Contestador; para pruebas específicas de un proyecto con dependencias ya instaladas se puede proporcionar una ruta explícita con `scripts/Start-Contestador.ps1 -ExtraPythonPath ...`. No se añade automáticamente el entorno de otro proyecto.


[Documentación anterior, no acreditada](docs/README_HISTORICO_1_1_0.md).
