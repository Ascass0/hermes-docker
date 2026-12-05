---
bump: minor
refs: F-001
---
### Añadido
- Runner de contenedores efímeros: con `delegation.container_runner.enabled: true`, cada tarea delegada puede ejecutarse en un contenedor propio que se elimina al terminar. El flag viene desactivado por defecto y, sin activarlo, la delegación no cambia.
- Limitaciones de esta entrega: todavía no hay proxy del socket de Docker y el contrato de sandbox se define con una sola imagen.
