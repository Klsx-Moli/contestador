# Release candidata rc3: inicio canónico en Windows

- Código de recuperación de estado y registro independiente de recibos: rc3.
- Un único lanzador habitual, puerto loopback 8000, identidad de raíz y versión verificadas por /api/health. No se abre otro servicio que coincida solo por nombre.
- `start_contestador.bat -NoBrowser` inicia en segundo plano; repetirlo sobre la misma instancia no duplica el servidor.
- La carpeta runtime, bases de datos, trabajo aislado y logs son locales y están excluidos de Git.
- En una instalación reconciliada deben conservarse las copias anteriores de las bases y los worktrees mediante traslado Git verificado; no debe reconstruirse un recibo perdido ni modificar una ejecución indeterminada.
- La aceptación de tareas con pruebas congeladas está demostrada. No equivale al cierre universal de cualquier aplicación ni sustituye una revisión semántica. No autoaprobar objetivos abiertos.
