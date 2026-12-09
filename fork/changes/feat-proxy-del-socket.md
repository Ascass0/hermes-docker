---
bump: minor
refs: F-001, ADR-005
---
### Añadido
- Proxy propio del socket de Docker para el runner de contenedores efímeros: con `delegation.container_runner.enabled: true`, el runner solo llega a Docker por el endpoint de `delegation.container_runner.docker_host` (un socket Unix que no sea el del daemon), y el proxy rechaza todo lo que no sea una operación del runner (contenedores privilegiados, binds, `pull`, `exec` o `rm` sobre contenedores no gestionados).
- Imagen del proxy y despliegue de referencia en `fork/deploy/`: solo el proxy monta el socket del daemon; el agente no.
- Con el runner activo, `docker_host` es obligatorio; sin activarlo, nada cambia.
