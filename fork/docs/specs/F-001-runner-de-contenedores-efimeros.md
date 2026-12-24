# F-001 · Runner de contenedores efímeros por tarea

- Estado: implementada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-004, ADR-005, ADR-006
- Sustituye a: —
- Seguridad: datos sensibles (secretos del agente), acceso al daemon de Docker, aislamiento entre tareas
- Enmienda 2026-12-24: prefijo `container-runner` en lugar del anterior ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)); no cambia el sentido de ningún criterio.

## Contexto

- Upstream comparte el contenedor del padre entre subagentes: con Docker persistente, por la clave de perfil; con aislamiento por sesión, por un alias del hijo al padre.
- El bucle del subagente corre en el contenedor del agente; solo la ejecución de tools va al sandbox ([modelo de ejecución](../02-cambios-sobre-upstream.md#modelo-de-ejecución-contexto-común)).

## Objetivo

- Cada tarea delegada ejecuta sus tools en un contenedor propio, endurecido y efímero, que no existe al terminar la tarea.

## Fuera de alcance

- Elegir engine o runtime distinto del local: F-010.
- Contratos, enum y filtrado de tools: F-002, F-003, F-004.
- Artefactos y manifiesto: F-006. Límite de concurrencia: F-007.

## Comportamiento

- Flag: `delegation.container_runner.enabled` (por defecto `false`).

| Paso | Regla |
|---|---|
| 1 | Al delegar, el runner resuelve el contrato del tipo de subagente (F-002) |
| 2 | Obtiene un permiso del proveedor de capacidad (F-007); sin permiso, la tarea espera en cola |
| 3 | Prepara el directorio de artefactos de la tarea (F-006) |
| 4 | Resuelve engine y runtime del contrato (F-010); sin F-010 activo o sin catálogo, engine local y runtime por defecto del daemon |
| 5 | Crea el contenedor en ese engine (requisitos abajo) y lo verifica con `docker inspect` |
| 6 | Ejecuta las tools del subagente con `docker exec` en ese contenedor |
| 7 | Al terminar (éxito, error, timeout o cancelación): espera a que no haya ejecución activa, genera el manifiesto (F-006), elimina el contenedor y libera el permiso |

Requisitos del contenedor:

- Imagen del contrato, siempre por digest.
- Runtime OCI resuelto (`--runtime`), si no es el por defecto.
- Proceso init como PID 1 (`--init` o init en la imagen) más un proceso de espera.
- Usuario no root con UID compatible con el del agente.
- Hardening del backend Docker de Hermes: `--cap-drop ALL` con las capacidades mínimas, `no-new-privileges`, límite de PIDs, tmpfs limitados.
- Límites de CPU, memoria, PIDs y timeout del contrato.
- Red del contrato (por defecto `none`).
- Ninguna variable de entorno con secretos, ni al crear el contenedor ni en cada `docker exec`.
- Ningún montaje que no venga del contrato.
- Etiquetas de ciclo de vida:

| Etiqueta | Valor |
|---|---|
| `container-runner.managed` | `1` |
| `container-runner.kind` | `subagent` |
| `container-runner.agent` | perfil del agente |
| `container-runner.subagent` | tipo de subagente |
| `container-runner.task-id` | ID de la tarea |
| `container-runner.sandbox-id` | Identificador único del sandbox; la limpieza filtra por él, porque dos IDs de tarea pueden coincidir una vez saneados como etiqueta |
| `container-runner.engine` | engine en el que corre (F-010) |
| `container-runner.runtime` | runtime OCI con el que corre (F-010) |

- Reaper: al arrancar y de forma periódica, elimina los contenedores con `container-runner.managed=1` cuyo agente no tenga esa tarea activa; recorre todos los engines del catálogo (F-010). Reutiliza el reaper de huérfanos de upstream donde sea posible.
- Acceso a Docker: el runner llega al daemon solo por el endpoint del proxy del socket (`delegation.container_runner.docker_host`), que solo permite las operaciones de esta spec; nunca con el socket montado ([ADR-005](../producto/ADR-005-el-runner-solo-llega-a-docker-por-un-proxy-propio-del-socket.md)).
- Imágenes, montajes y flags los construye el runner desde el contrato; el modelo no puede influir en ellos.

## Modos de fallo

Todos fallan cerrado: la tarea devuelve error, no se crea nada y no hay alternativa con el contenedor del padre ni con el backend local.

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | La imagen no va por digest o no está en el engine | Error de la tarea; nunca `pull` implícito | AC-07 |
| FM-02 | No se puede crear el contenedor o no se puede verificar | Se elimina lo creado y la tarea falla | AC-08 |
| FM-03 | La política de terminal del agente no se puede resolver | Error de la tarea, sin contenedor | AC-09 |
| FM-04 | El subagente iría enrutado a otro perfil, cuya política de terminal sustituiría a la del runner | Error de la tarea, sin contenedor | AC-09 |
| FM-05 | Un timeout deja vivo el hilo del subagente | Se elimina el contenedor; el hilo no puede recrearlo ni ejecutar en el entorno del agente | AC-10 |
| FM-06 | El endpoint de Docker falta, apunta al socket del daemon en lugar de al proxy o el proxy no responde | Error de la tarea, sin contenedor | AC-13 |
| FM-07 | El subagente pide actuar en otro dispositivo (el ordenador del usuario o una máquina SSH) | Llamada rechazada, sin ejecutar nada | AC-15 |

## Criterios de aceptación

- **AC-01**: MIENTRAS `delegation.container_runner.enabled` sea `false`, la delegación DEBE ser idéntica a upstream: sin overrides, sin política propia y sin llamadas a Docker.
- **AC-02** [SEG]: CUANDO se delega una tarea, el runner DEBE crear un contenedor con la imagen por digest, las etiquetas y el hardening, comprobados en `docker inspect`.
- **AC-03**: CUANDO la tarea termina con éxito, error, timeout o cancelación, el runner DEBE eliminar su contenedor y liberar el permiso de capacidad.
- **AC-04** [SEG]: CUANDO se delegan dos tareas, el runner DEBE darles contenedores distintos y ninguna DEBE ver los ficheros de la otra.
- **AC-05** [SEG]: SI una variable con secreto está presente en el agente, ENTONCES el runner NO DEBE incluirla en el entorno del contenedor ni de `docker exec`.
- **AC-06** [SEG]: SI el contrato no declara red, ENTONCES el contenedor DEBE tener `NetworkMode=none` y ninguna interfaz salvo `lo`.
- **AC-07** [SEG]: SI la imagen del contrato no va por digest o no está en el engine, ENTONCES el runner DEBE fallar la tarea sin hacer `pull`.
- **AC-08** [SEG]: SI `docker inspect` no confirma algún requisito del contenedor, ENTONCES el runner DEBE eliminarlo y fallar la tarea.
- **AC-09** [SEG]: SI la política de terminal del agente no se puede resolver o la tarea iría enrutada a otro perfil, ENTONCES el runner DEBE fallar la tarea sin crear contenedor.
- **AC-10** [SEG]: CUANDO una tarea supera su timeout, el runner DEBE eliminar el contenedor e impedir que el hilo del subagente lo recree o ejecute en el entorno del agente.
- **AC-11**: CUANDO se crea el contenedor, su PID 1 DEBE ser un init y no DEBEN quedar procesos `<defunct>`.
- **AC-12**: CUANDO el reaper se ejecuta, DEBE eliminar en todos los engines los contenedores `container-runner.managed=1` sin tarea activa en su agente.
- **AC-13** [SEG]: SI `delegation.container_runner.docker_host` falta, apunta al socket del daemon o el proxy no responde, ENTONCES el runner DEBE fallar la tarea sin crear contenedor; y el despliegue de referencia NO DEBE montar el socket en el agente ni en el sandbox.
- **AC-14** [SEG]: CUANDO el proxy recibe una operación fuera de la lista permitida (crear un contenedor privilegiado o con binds, `exec` o `rm` en un contenedor no gestionado, `images/create`), DEBE rechazarla con 403 sin llegar al daemon.
- **AC-15** [SEG]: SI un subagente con contenedor pide actuar en otro dispositivo (argumento `device` distinto de `agent`), ENTONCES el runner DEBE rechazar la llamada sin ejecutarla.

## Notas

| Criterio | Eval ([mecanismo](../04-medicion-y-ci.md#evals-del-mecanismo)) |
|---|---|
| AC-01 | — (tests de upstream y propios de la [CI del fork](../04-medicion-y-ci.md#en-cada-pr)) |
| AC-02, AC-03 | Ciclo de vida |
| AC-04 | Aislamiento |
| AC-05 | Secretos |
| AC-06 | Red |
| AC-11 | Zombis (el prototipo solo comprueba el init) |
| AC-12 | Reaper |
| AC-13, AC-14 | Proxy del socket |
| AC-15 | — (tests de `tests/fork/container_runner/test_hooks.py`) |

- Validación: el prototipo confirmó que bastan dos enganches en el cierre y la creación del hijo, sin tocar el bucle de delegación. También mostró que el backend Docker de upstream añade montajes, variables y sondas que la configuración no controla ([informe de validación](../validation-report.md#5-prototipo-mínimo-paso-3), sección 5).
- Extensión propuesta (borrador, no cambia esta spec hasta aprobarse): etiqueta `container-runner.engagement` ([F-013](F-013-engagements.md)) y pasarela de egreso previa al sandbox con red `controlled`, que cambia la comprobación de red de `docker inspect` ([F-011](F-011-red-con-egreso-controlado.md)).

### Primera entrega (sin F-002, F-006, F-007 ni F-010)

- Cubre AC-01 a AC-12. AC-13 y AC-14 (proxy del socket) van en la «Segunda entrega», que cierra F-001 y la pasa a `implementada`. El runner nunca monta el socket.
- Backend: propio, derivado de `BaseEnvironment` ([ADR-004](../producto/ADR-004-el-sandbox-por-tarea-es-un-backend-propio-del-fork.md)), con `create_sandbox`, `Sandbox.exec` y `Sandbox.destroy`; el listado de gestionados vive en el reaper. No se crea `ExecutionBackend` (lo introduce F-010) ni un gancho de artefactos (lo introduce F-006).
- Contrato transitorio, hasta que F-002 lo sustituya: `delegation.container_runner.image` (por digest `@sha256:<64 hex>`, una imagen para todos los tipos) y valores por defecto fijos, todos configurables bajo `delegation.container_runner.*`:

| Clave | Por defecto |
|---|---|
| `cpus` | `1` |
| `memory` | `1g` |
| `pids_limit` | `256` |
| `timeout_seconds` | `600` |
| red | `none` |
| usuario | UID y GID del proceso del agente, no root |
| montajes | ninguno |
| sistema de ficheros | raíz de solo lectura; `tmpfs` limitados en `/tmp` y en `/work` (directorio de trabajo) |
| `container-runner.engine` | `local` |
| `container-runner.runtime` | `default` (el del daemon; sin `--runtime`) |

- Capacidad: `CapacityProvider.acquire(agent, engine, weight)` y `release(permiso)`; la implementación de F-001 concede siempre. La cola de «la tarea espera» (pasos 2 y 7) la aporta F-007, no esta entrega.
- Reaper propio (el de upstream filtra por `hermes-agent=1` y `status=exited`, no sirve): solo toca contenedores `container-runner.managed=1` con su `container-runner.agent` cuyo `container-runner.sandbox-id` no está en el registro de tareas activas del proceso y con más de 60 s de vida. Supone un proceso por perfil de agente.
- Un test de contrato de `BaseEnvironment` en `tests/fork/` avisa si una sincronización cambia la interfaz que usa el backend.
- El reaper arranca con el primer sandbox del proceso, no al iniciar el proceso (eso exigiría otro enganche en upstream): los huérfanos de un fallo previo permanecen hasta ese momento.
- Al vencer el timeout de un `exec` se mata el cliente `docker exec`, pero el proceso sigue vivo en el contenedor hasta `destroy`; lo acotan los límites de PIDs, CPU y memoria.
- La salida de `docker exec` tiene tope (8 MiB) y se marca como truncada si lo supera.
- Si el proceso termina a mitad de una delegación, el contenedor sobrevive hasta que el reaper del siguiente proceso lo elimine.
- Dentro del sandbox se omiten las aprobaciones de comandos peligrosos, como en el backend Docker de upstream: la frontera es el aislamiento del contenedor.

### Segunda entrega (proxy del socket)

- Cubre AC-13, AC-14 y FM-06, según [ADR-005](../producto/ADR-005-el-runner-solo-llega-a-docker-por-un-proxy-propio-del-socket.md): proxy propio en `tools/container_runner/socket_proxy/`, socket Unix en un volumen compartido y despliegue de referencia en `fork/deploy/compose.yaml`.
- Operaciones permitidas (API de Docker, prefijo de versión normalizado): `HEAD /_ping`, `GET /version`, `GET /images/<ref>/json`, `POST /containers/create` (cuerpo validado con las reglas de `check_run_args`), `POST /containers/<id>/wait?condition=next-exit`, `POST /containers/<id>/start`, `GET /containers/<id>/json`, `GET /containers/json` con filtro de etiqueta, `POST /containers/<id>/exec`, `POST /exec/<id>/start`, `GET /exec/<id>/json` y `DELETE /containers/<id>?force=1`. Las operaciones sobre un contenedor existente solo valen para `container-runner.managed=1`.
- Fuera de esta entrega: volúmenes (F-006), allowlist de imágenes MCP (F-005), `--network container:` (F-011) y el canal de control (F-013); cada una amplía la lista en su spec.
- La pertenencia solo comprueba `container-runner.managed=1`, no el agente: se asume un proxy por agente.
- `HostConfig.Runtime` se rechaza (clave desconocida) hasta que F-010 amplíe la política.
- Antes de un `create`, el proxy deniega imágenes con `VOLUME` y cuenta los contenedores gestionados con un tope fijo (64).
