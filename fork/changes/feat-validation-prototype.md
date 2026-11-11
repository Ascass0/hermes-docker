---
bump: minor
refs: F-001
---
### Añadido
- Prototipo de runner de contenedores efímeros por tarea para los subagentes delegados, detrás de `delegation.container_runner.enabled` (desactivado por defecto). Con el flag apagado el comportamiento no cambia.
- Clave de prototipo `delegation.container_runner.image` para indicar la imagen del contenedor por digest.
