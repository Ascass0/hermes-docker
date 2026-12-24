---
bump: minor
refs: F-001, ADR-006
---
### Cambiado
- El fork se define como infraestructura reutilizable de propósito general para herramientas de búsqueda y reporte de vulnerabilidades, sobre la que construyen los proyectos consumidores.
- Cambio incompatible: el prefijo de la interfaz pública del runner y del proxy pasa a `container-runner` (etiquetas, nombres de contenedor, volúmenes, imagen, backend de terminal `container_runner_sandbox` y la ruta del socket en `delegation.container_runner.docker_host`). Hay que reconstruir la imagen del proxy y actualizar `docker_host`; no hay alias para el prefijo anterior.
- Antes de actualizar un despliegue existente, bájalo con su compose anterior y elimina sus contenedores gestionados: ni el reaper ni el proxy nuevos los ven, y el proxy antiguo seguiría con el socket de Docker montado.
