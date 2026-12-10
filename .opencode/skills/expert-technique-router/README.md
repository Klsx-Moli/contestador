# Expert Technique Router Universal v2.0.0

Autor original: moli. Adaptación universal del skill original de septiembre de 2026.

## Integración rápida

1. Agente con soporte de skills: copia `expert-technique-router/` a la carpeta activa de skills
   (o instala con `python tools/install.py --skills-root "RUTA_EXISTENTE"` desde esta carpeta).
   El instalador solo crea una instalación nueva; nunca reemplaza una existente.
2. Agente con instrucciones persistentes: incorpora el contenido íntegro de `SKILL.md`.
   Si puede leer archivos, puedes usar `AGENTS_BOOTSTRAP.md` para cargarlo en cada tarea.
3. Hermes: identifica primero la carpeta activa. Si utiliza SOUL.md, integra manualmente
   `SOUL_BOOTSTRAP.md` sin reemplazar tus instrucciones. Recarga el agente y verifica la carga.
4. Agente propio/API: agrega el texto de SKILL.md a las instrucciones del agente; los conectores,
   modelos, herramientas, permisos, planificador y estado los proporciona tu aplicación.
5. Autoagente recurrente: invoca ciclos acotados desde el scheduler del host, con lease exclusivo
   y cancelación real, límites acumulativos y almacenamiento duradero. Usa el protocolo del
   skill. Nunca programes recurrencia solamente pegando un prompt; el host debe soportarla.

### Si ya tienes la versión anterior

Conserva una copia de la carpeta actual y su catálogo. No ejecutes el instalador sobre ella.
Prueba esta versión en una carpeta/entorno aislado; compara los dos SKILL.md. Solo cuando decidas
migrar, sustituye el SKILL.md y añade las referencias universales y el bootstrap. Mantén cualquier
catálogo T001–T130 auténtico existente intacto. La plantilla incluida NO contiene las 130 técnicas.
No se proporciona un registro histórico reconstruido ni se cambia su numeración.

### Validación opcional del checkpoint

`python tools/validate_checkpoint.py examples/checkpoint.json`

El ejemplo es ilustrativo, no evidencia real. La herramienta solo verifica estructura y coherencia
básica de finalización. No autentica evidencias, no bloquea concurrencia, no concede permisos,
no controla costes y no ejecuta tareas. El host debe gestionar persistencia/leases/idempotencia,
validar efectos y aplicar límites reales.

### Prueba de carga (en el agente objetivo)

Pide al agente: «Sin ejecutar acciones externas, prepara el plan para comparar tres alternativas
para un problema real; explica qué modo, métodos, herramientas y criterios de aceptación usarías».
Comprueba que reconoce U01–U24, no inventa T001–T130, no delega sin motivo y no afirma haber
actuado. Después prueba una tarea simple y una tarea con riesgo; verifica que el router cambia de
modo. Para autonomía, prueba dos ciclos con estado persistido, una interrupción y un efecto
ambiguo en sandbox antes de habilitar trabajo real. No se ha certificado compatibilidad con ningún
host concreto; las instrucciones de carga y las capacidades dependen de su implementación.

### Archivos

- `SKILL.md`: núcleo autónomo, puede utilizarse solo.
- `AGENTS_BOOTSTRAP.md`, `SOUL_BOOTSTRAP.md`: carga persistente según host.
- `references/universal-methods.md`: técnicas U01–U24 y comprobaciones.
- `references/techniques-t001-t130.template.md`: plantilla original, opcional.
- `examples/checkpoint.json`: ejemplo ficticio de continuidad.
- `tools/install.py`: instalación explícita no destructiva, Python 3.
- `tools/validate_checkpoint.py`: validador opcional, Python 3 sin dependencias externas.
- `tests/`: pruebas locales de las dos utilidades.
- `legacy/`: copia original de SKILL.md y bootstrap; referencia, no cargar como instrucciones activas.

## Límites

Un skill de instrucciones no es un sistema multiagente ejecutable por sí mismo. No incluye
proveedores de modelos, scheduler, sandbox, servicios externos ni herramientas de terceros.
Los roles virtuales no son revisores independientes. Los presupuestos se hacen cumplir en el host.
La calidad del enrutamiento depende del modelo y debe medirse con tareas reales.
