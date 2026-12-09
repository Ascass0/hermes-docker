# ADR-005 · El runner solo llega a Docker por un proxy propio del socket

- Estado: aceptado
- Fecha: 2026-12-09
- Categoría: producto
- Formato: compacto

## Contexto

- AC-13 de F-001 exige que el contenedor del agente acceda a Docker solo por un proxy del socket, nunca con el socket montado ([spec](../specs/F-001-runner-de-contenedores-efimeros.md)). La primera entrega no lo cubre: el runner hereda `DOCKER_HOST` del entorno y el fork no tiene despliegue propio.
- Quien llega al daemon controla el host: un `containers/create` con `Privileged` o con bind de `/` equivale a root. Filtrar solo por método y ruta no basta, y F-005 (AC-05) ya exige rechazar imágenes fuera de una allowlist, que requiere leer el cuerpo.
- Inventario de la API que usa el runner con Docker real: `_ping`, `version`, `containers/create`, `wait?condition=next-exit` (el CLI lo llama antes de `start` en `docker run -d`), `start`, `json`, `exec` (create, start secuestrado con `Upgrade: tcp`, json), `DELETE containers?force=1`, `containers/json` filtrado por etiqueta e `images/<ref>/json`.

## Decisión

1. El runner DEBE llegar a Docker solo por el endpoint de `delegation.container_runner.docker_host`, obligatorio con el flag activo. El CLI DEBE recibir ese endpoint y ningún `DOCKER_CONTEXT`; si falta o apunta al socket del daemon, la tarea DEBE fallar sin crear nada.
2. El proxy DEBE ser un servicio propio del fork, en `tools/container_runner/socket_proxy/` y solo con la biblioteca estándar de Python, desplegado como contenedor aparte que es el único con el socket del daemon montado.
3. El proxy DEBE permitir solo las operaciones del inventario (incluido `wait?condition=next-exit`) y rechazar el resto con 403 sin llegar al daemon. `exec`, `inspect`, `rm` y `start` DEBEN limitarse a contenedores `dockerai.managed=1`; `images/create` DEBE rechazarse.
4. El proxy DEBE validar el cuerpo de `containers/create` con las reglas de `check_run_args`: sin `Privileged`, binds, montajes ni namespaces del host, `CapDrop=ALL`, imagen por digest y etiquetas `dockerai.*`. DEBE reconstruir la petición ascendente desde los campos validados (cabeceras de una lista mínima, cuerpo con los mismos bytes que validó) y fallar cerrado ante lo que no pueda interpretar. Además DEBE exigir `NetworkMode` igual a `none` y topes de recursos y opciones de tmpfs estrictas, porque el cliente del proxy no es de confianza. (Enmienda 2026-12-09: tras la revisión de seguridad se concreta que el cliente del proxy no es de confianza: red none, topes, tmpfs estricta y etiquetas exactas; no cambia el sentido de la decisión.)
   - El proxy DEBE denegar imágenes con volúmenes declarados y limitar el número de contenedores gestionados.
5. El transporte DEBE ser un socket Unix en un volumen compartido con un nombre que no sea `docker.sock`. El proxy NO DEBE escuchar por TCP.
6. El despliegue de referencia DEBE vivir en `fork/deploy/compose.yaml`, sin tocar los ficheros de upstream, y su imagen DEBE usar una base fijada por digest, un usuario sin privilegios y capacidades mínimas.
7. La allowlist cubre solo las operaciones de F-001; F-005, F-006, F-010 y F-013 la amplían en sus propias specs.

## Rechazado

- `tecnativa/docker-socket-proxy` y `wollomatic/socket-proxy`: filtran por familia de endpoint o regex y no impiden un `create` privilegiado; añaden una dependencia externa.
- Plugin de autorización del daemon: queda fuera del fork y afecta a todos los clientes.
- Solo despliegue, sin comprobación en el runner: no se puede verificar con tests.
- TCP en red interna: con `network_mode: host` quedaría al alcance de cualquier proceso del host.

## Consecuencias

- **+** El único componente con el socket tiene una política mínima y comprobable.
- **+** Sin dependencias nuevas ni cambios en ficheros de upstream.
- **−** Un proxy propio hay que mantenerlo; el reenvío de conexiones secuestradas (`exec -i`) es delicado.
- **riesgo** Una evasión del filtro por reinterpretar la petición distinto al daemon → se reconstruye la petición con el cuerpo validado y los evals prueban rechazos con Docker real.
- **riesgo** Cambios de versión de la API → la política normaliza el prefijo `/vX.Y` sin abrir rutas.

## Impone

- [criterio] revisor-seguridad y revisor-fallos comprueban la política y el reenvío.
- [script] `fork/scripts/fork_evals.sh` ejecuta los evals de AC-13 y AC-14 con Docker real.
