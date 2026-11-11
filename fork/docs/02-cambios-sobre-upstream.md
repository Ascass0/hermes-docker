# 02 · Cambios sobre upstream

Especificación de cada cambio del fork. Cada uno tiene un ID estable, un flag de configuración, tests propios y una entrada en `FORK_CHANGES.md` ([formato](05-registro-de-divergencias.md)).

> Los módulos de upstream implicados en cada cambio se determinaron en la [validación inicial](procedure/07-validacion-inicial.md) y están en el [informe de validación](validation-report.md#42-enganches-por-cambio), con ruta y línea. Los ficheros previstos de cada cambio se registran en `FORK_CHANGES.md` y la clasificación de rutas en el [mapa de rutas](../upstream-paths.yaml).

## Modelo de ejecución (contexto común)

El **bucle del subagente** (llamadas al LLM, interpretación de tool calls, gestión de contexto) corre en el contenedor del agente, como en Hermes oficial. Solo la **ejecución** de las tools (`terminal`, ficheros, `execute_code`) ocurre en el contenedor efímero del subagente, mediante `docker exec`.

Consecuencias:

- El sandbox no contiene credenciales: ni claves del LLM ni tokens de MCP.
- El contexto vuelve al agente de forma nativa.
- La imagen del subagente solo necesita la toolchain de su especialidad.

---

## F-001 · Runner de contenedores efímeros por tarea

**Flag:** `delegation.container_runner.enabled` (por defecto `false`).

**Comportamiento:**

1. Al delegar, el runner resuelve el contrato del tipo de subagente (F-002).
2. Obtiene un permiso de concurrencia del proveedor de capacidad (F-007). Si no lo obtiene, la tarea espera en cola.
3. Prepara el directorio de artefactos de la tarea (F-006).
4. Resuelve el entorno de ejecución (engine y runtime) del contrato (F-010). Sin F-010 activo, o sin catálogo, usa el engine local y el runtime por defecto del daemon: el comportamiento es el de esta especificación.
5. Crea el contenedor en ese engine con:
   - La imagen del contrato, **siempre por digest**.
   - El runtime OCI resuelto (`--runtime`), si no es el por defecto.
   - Un proceso init como PID 1 (`--init` o init incluido en la imagen) más un proceso de espera, para poder hacer `docker exec` y que los procesos huérfanos se recojan.
   - Usuario no root con UID compatible con el del agente.
   - El hardening del backend Docker de Hermes: `--cap-drop ALL` con las capacidades mínimas, `no-new-privileges`, límite de PIDs, tmpfs limitados.
   - Los límites de CPU, memoria, PIDs y timeout del contrato.
   - La red del contrato (por defecto `none`).
   - Ninguna variable de entorno con secretos, ni al crear el contenedor ni en cada `docker exec`.
   - Ningún montaje que no venga del contrato.
   - Las etiquetas de ciclo de vida (ver abajo).
   - Después de crearlo, el runner inspecciona el contenedor real (`docker inspect`) y comprueba todo lo anterior. Si algo no se cumple, lo elimina y la tarea falla.
6. Las tools del subagente se ejecutan con `docker exec` en ese contenedor.
7. Al terminar la tarea (éxito, error, timeout o cancelación): espera a que no haya ejecución activa, genera el manifiesto (F-006), elimina el contenedor y libera el permiso de capacidad.

**Etiquetas:**

| Etiqueta | Valor |
|---|---|
| `dockerai.managed` | `1` |
| `dockerai.kind` | `subagent` |
| `dockerai.agent` | perfil del agente |
| `dockerai.subagent` | tipo de subagente |
| `dockerai.task-id` | ID de la tarea |
| `dockerai.sandbox-id` | Identificador único del sandbox; la limpieza filtra por él, porque dos IDs de tarea pueden coincidir una vez saneados como etiqueta |
| `dockerai.engine` | engine en el que corre (F-010) |
| `dockerai.runtime` | runtime OCI con el que corre (F-010) |

**Reaper:** al arrancar y de forma periódica, elimina los contenedores con `dockerai.managed=1` cuyo agente no tenga esa tarea activa. Recorre **todos los engines del catálogo** (F-010), no solo el local. Reutiliza la lógica del reaper de huérfanos de upstream donde sea posible.

**Acceso a Docker:** el contenedor del agente accede al daemon a través de un **proxy del socket** que solo permite las operaciones necesarias. Nunca con el socket montado directamente. Las imágenes, montajes y flags los construye el runner desde el contrato; el modelo no puede influir en ellos.

**Modos de fallo** (todos fallan cerrado: la tarea devuelve error, no se crea nada y no hay alternativa con el contenedor del padre ni con el backend local):

- La imagen no va por digest o no está disponible en el engine. El runner nunca hace `pull` implícito.
- No se puede crear el contenedor o no se puede verificar.
- La política de terminal del agente no se puede resolver.
- El subagente iría enrutado a otro perfil, cuya política de terminal sustituiría a la del runner.
- Un timeout deja vivo el hilo del subagente: el contenedor se elimina igual, y el hilo no puede recrearlo ni ejecutar nada en el entorno del agente.

**Criterios verificables** (evals del [mecanismo](04-medicion-y-ci.md#evals-del-mecanismo)):

| Criterio | Eval |
|---|---|
| Con el flag desactivado, la delegación es idéntica a upstream: sin overrides, sin política propia y sin llamadas a Docker | — (tests de upstream y propios de la [CI del fork](04-medicion-y-ci.md#en-cada-pr)) |
| El contenedor existe durante la tarea con la imagen por digest, las etiquetas y el hardening, comprobados en `docker inspect`, y no existe tras éxito, error, timeout y cancelación | Ciclo de vida |
| Dos tareas tienen contenedores distintos y ninguna ve los ficheros de la otra | Aislamiento |
| Una variable con secreto presente en el agente no aparece en el entorno de `docker exec` | Secretos |
| `NetworkMode=none` y sin interfaces salvo `lo` | Red |
| PID 1 es un init y no quedan procesos `<defunct>` (el prototipo solo comprueba el init) | Zombis |

**Diferencia con upstream:** upstream comparte el contenedor del padre entre subagentes: con Docker persistente, por la clave de perfil; con aislamiento por sesión, por un alias del hijo al padre. Aquí cada tarea tiene el suyo.

**Validación:** el prototipo de la validación inicial confirmó que basta con dos enganches en el cierre y la creación del hijo, sin tocar el bucle de delegación. También mostró que el backend Docker de upstream añade montajes, variables y sondas que la configuración no controla ([informe de validación](validation-report.md#5-prototipo-mínimo-paso-3), sección 5).

---

## F-002 · Registro de contratos de subagente

**Flag:** activado junto con F-001.

**Comportamiento:**

- Carga los contratos (`contract.yaml`) desde las rutas configuradas.
- Los valida contra un esquema **al arrancar**. Un contrato inválido impide el arranque con un error que indica el fichero y el campo.
- Resuelve las imágenes a digest mediante un fichero lock (`subagents.lock`).
- Aplica la precedencia de configuración:

```
valores por defecto  <  contrato del subagente  <  claves bloqueadas por el agente
```

Las claves bloqueadas (`network`, `mcp_allow`, `mounts`, `image`, `privileged` y, con F-010, `execution`) no pueden ampliarse desde capas inferiores. Una ampliación se **rechaza**, no se corrige en silencio.

Impedir el arranque exige un enganche en el núcleo: un plugin no puede abortarlo, porque sus errores de carga se registran y se ignoran ([informe de validación](validation-report.md#42-enganches-por-cambio)).

El formato del contrato se especifica en DOckerAI: `docs/specs/subagent-contract.md`.

---

## F-003 · `delegate_task` con enum de tipos

**Flag:** activado junto con F-001.

**Comportamiento:**

- El schema de `delegate_task` se genera dinámicamente a partir de los contratos permitidos para el agente.
- El campo `subagent` es un enum. El modelo no puede pedir un tipo inexistente.
- La descripción de la tool incluye, para cada tipo, su `description`, `capabilities` y `cannot`.
- El modelo **no** elige toolsets: los fija el contrato.
- `acceptance` (criterio de aceptación verificable) es obligatorio.
- Los subagentes no reciben `delegate_task`: la jerarquía es de dos niveles.

Upstream ya cumple dos de estos requisitos: el modelo no elige toolsets y, con `delegation.max_spawn_depth: 1` (por defecto), ningún subagente recibe `delegate_task`. El enum y la descripción por tipo caben en un proveedor de delegación. El schema de upstream solo marca `goal` como obligatorio, así que `acceptance` se valida al enrutar la tarea o con un cambio pequeño en el schema ([informe de validación](validation-report.md#42-enganches-por-cambio)).

```python
delegate_task(tasks=[
    {"subagent": "validator-python",
     "goal": "...",
     "context": "...",
     "acceptance": "..."}
])
```

---

## F-004 · Filtrado de tools y MCPs por contrato

**Comportamiento:**

- Cada subagente ve solo los toolsets de su contrato.
- Ve solo las tools MCP de su `mcp_allow`, que se define **por tool** (`servidor.tool`), no por servidor.
- `mcp_allow` debe ser un subconjunto de los MCPs asignados a su agente. En caso contrario, el contrato es inválido.
- Las llamadas MCP salen del contenedor del agente, no del sandbox. Los sandboxes no están en la red de los MCPs.
- La salida de un MCP se trata como dato no confiable.

Requiere `delegation.inherit_mcp_toolsets: false`: con el valor por defecto, upstream vuelve a añadir al subagente los toolsets MCP del agente ([informe de validación](validation-report.md#42-enganches-por-cambio)).

---

## F-005 · Ciclo de vida de MCPs bajo demanda

**Comportamiento:**

- Los MCPs de un agente se declaran en su configuración. El modelo nunca decide qué arrancar.
- Un MCP en contenedor se **arranca en la primera llamada** a una de sus tools y se **para tras un tiempo de inactividad** (`idle_ttl`).
- Si el agente se detiene, se paran sus MCPs.
- Etiquetas: `dockerai.managed=1`, `dockerai.kind=mcp`, `dockerai.agent`, `dockerai.mcp`. El reaper limpia los huérfanos.
- Cuando dos agentes comparten un MCP con credenciales distintas, cada agente tiene su propia instancia.
- Las credenciales de cada MCP tienen el alcance mínimo y se inyectan solo en el contenedor del MCP.
- El arranque pasa por el mismo proxy del socket que F-001, con una allowlist de imágenes MCP declaradas.

**Alternativa a evaluar antes de implementar:** el MCP Gateway de Docker, si cubre el arranque bajo demanda, la parada y la limpieza.

Upstream ya cubre el arranque en la primera llamada (`mcp_servers.<n>.lazy`) y la parada por inactividad de los MCP stdio (`idle_timeout_seconds`). Este cambio se reduce a lo que falta: las etiquetas, el borrado del contenedor, una instancia por agente, la parada al detenerse el agente (el CLI no para los MCP al salir) y la allowlist de imágenes ([informe de validación](validation-report.md#42-enganches-por-cambio)).

---

## F-006 · Artefactos `/input` y `/output`

**Almacenamiento:** un volumen con nombre (`dockerai-artifacts`). No se usan bind mounts: las rutas de un bind mount se resuelven en el host, no en el contenedor del agente.

**Estructura:** `/artifacts/<task-id>/input` y `/artifacts/<task-id>/output`.

**Montajes:**

| Contenedor | Monta | Modo |
|---|---|---|
| Agente | Volumen completo en `/artifacts` | Lectura y escritura |
| Subagente | `<task-id>/input` en `/input` | Solo lectura |
| Subagente | `<task-id>/output` en `/output` | Lectura y escritura |

El montaje de subrutas usa `volume-subpath`, que requiere una versión reciente de Docker Engine. Verificado con Docker Engine 29.3.1 y `runc`: `/input` de solo lectura, `/output` con escritura y sin acceso a las rutas de otras tareas ([informe de validación](validation-report.md#5-prototipo-mínimo-paso-3)). La versión mínima queda por fijar. Alternativa: un volumen por tarea creado y borrado por el runner.

**Reglas:**

1. Al agente se le devuelve un **manifiesto**, no el contenido: ruta, tamaño, tipo MIME y hash SHA-256 de cada fichero de `/output`, junto con el resumen del subagente. El agente lee un fichero solo si lo necesita.
2. El manifiesto se genera cuando el contenedor ha terminado, nunca durante la ejecución.
3. Tamaño máximo de salida por tarea, declarado en el contrato. Superarlo marca la tarea como fallida con un motivo explícito.
4. Tiempo de vida de los artefactos recogidos; el reaper borra los directorios expirados.
5. El contenido de `/output` es dato no confiable.
6. `/input` nunca contiene secretos.

**Engines remotos (F-010):** un volumen con nombre solo existe en su engine. Si el sandbox corre en un engine con `artifacts: transfer`, el runner crea un volumen por tarea en ese engine, copia `/input` a través de la API de Docker antes de arrancar, copia `/output` de vuelta cuando el contenedor ha terminado (aplicando `max_size` durante la copia) y genera el manifiesto en local. Las reglas 1 a 6 no cambian.

---

## F-007 · Proveedor de capacidad

**Comportamiento:**

- El runner pide un permiso a un componente `CapacityProvider` antes de crear un contenedor.
- Implementación inicial: `FixedCapacity`, con un límite por agente, un límite por engine (F-010) y un límite global. Cada runtime puede declarar un peso (`weight`, por defecto 1) para que un sandbox en microVM consuma más capacidad que un contenedor.
- La interfaz admite en el futuro una implementación adaptativa que use métricas en tiempo real (CPU, memoria, rate limits del LLM, memoria de GPU para modelos locales), con histéresis para evitar oscilaciones. Cambiar de implementación no requiere tocar el runner.
- Expone métricas: permisos concedidos, tareas en cola, tiempo de espera.

---

## F-008 · Modelo por tipo de subagente

**Comportamiento:**

- El contrato puede declarar `model` (proveedor y nombre). Si no lo hace, el subagente usa el modelo del agente.
- Permite modelos locales servidos por Docker Model Runner.
- La elección de modelo se valida con evals; el campo existe para que cambiar de modelo sea configuración y no código.

Upstream ya permite elegir el modelo por tarea a través del proveedor de delegación, y un modelo para todos los subagentes (`delegation.model`). Este cambio se limita a que el proveedor de F-003 lea `model` del contrato, sin tocar upstream ([informe de validación](validation-report.md#42-enganches-por-cambio)).

---

## F-009 · Imagen slim

**Comportamiento:**

- Imagen del agente construida con los extras necesarios, sin plataformas de mensajería, voz, TTS, desktop, webapp ni backends no usados.
- Chromium solo si algún caso de uso lo requiere.
- Se mantiene el entrypoint con s6-overlay y la bajada de privilegios de upstream.
- Se publica con digest y metadatos de procedencia.

El `Dockerfile` de upstream instala Chromium, ffmpeg y todos los extras, así que la imagen slim necesita un Dockerfile propio que reutilice `docker/`. Obstáculo: el script de build de upstream exige que existan los frontends (TUI y dashboard) ([informe de validación](validation-report.md#42-enganches-por-cambio)).

Este cambio reduce la imagen, no el repositorio. La eliminación de código es un proceso separado ([07 · Purga](07-purga.md)).

---

## F-010 · Entornos de ejecución configurables

**Flag:** `delegation.execution.enabled` (por defecto `false`). Requiere F-001.

**Objetivo:** que quien despliega el fork decida **dónde** (engine) y **con qué aislamiento** (runtime) corre cada tipo de subagente, sin cambiar código y sin que el modelo intervenga. Con el flag desactivado o sin catálogo, el sistema se comporta exactamente como F-001.

### Conceptos

| Concepto | Qué es | Quién lo define |
|---|---|---|
| **Backend** | Implementación de la interfaz `ExecutionBackend` que sabe crear, ejecutar y destruir sandboxes. Hoy solo existe `docker` | El fork |
| **Engine** | Un destino concreto de ese backend: el daemon local a través del proxy del socket, o un daemon remoto con TLS | El operador, en el catálogo |
| **Runtime** | Runtime OCI registrado en un engine (`runc`, `runsc`, `kata`…), con su nivel de aislamiento | El operador, en el catálogo |
| **Nivel de aislamiento** | Escala ordenada: `container` < `kernel` < `vm` | Fija, definida por el fork |

Niveles:

| Nivel | Significado | Ejemplo de runtime |
|---|---|---|
| `container` | Kernel del host compartido, con el hardening de F-001 | `runc` |
| `kernel` | Kernel en espacio de usuario entre el sandbox y el host | gVisor (`runsc`) |
| `vm` | Kernel propio, frontera de hipervisor | Kata Containers |

El fork no asume qué runtimes hay instalados: el operador declara cada uno con el nivel que le corresponde. Que la declaración sea correcta es responsabilidad del operador, y la verifican los evals de aislamiento.

### Catálogo de entornos

Fichero declarado en `delegation.execution.catalog`. Si no existe, el runner usa un catálogo implícito equivalente a F-001:

```yaml
version: 1
default_engine: local
engines:
  local:
    backend: docker
    host: env:DOCKER_HOST          # el del contenedor del agente (proxy del socket)
    artifacts: volume              # volume | transfer
    capacity: { max_concurrent: 4 }
    runtimes:
      runc: { isolation: container }
    defaults:                      # runtime que se usa para cada nivel si el contrato no fija uno
      container: runc
```

Ejemplo con más aislamiento (los runtimes deben estar registrados en el daemon de ese engine):

```yaml
engines:
  local:
    backend: docker
    host: env:DOCKER_HOST
    artifacts: volume
    runtimes:
      runc:  { isolation: container }
      runsc: { isolation: kernel }
      kata:  { isolation: vm, weight: 3 }
    defaults: { container: runc, kernel: runsc, vm: kata }
  hostile:                         # nodo separado para cargas hostiles
    backend: docker
    host: tcp://hostile-node:2376
    tls: { ca: env:HOSTILE_CA, cert: env:HOSTILE_CERT, key: env:HOSTILE_KEY }
    artifacts: transfer
    capacity: { max_concurrent: 2 }
    runtimes:
      runsc: { isolation: kernel }
    defaults: { kernel: runsc }
```

Las credenciales TLS se referencian por variable de entorno, nunca con su valor.

### Campos del contrato

Todos opcionales, dentro de `execution`:

| Campo | Descripción | Si se omite |
|---|---|---|
| `isolation` | Nivel **mínimo** que necesita el tipo de subagente. Es portable: no depende de qué runtime tenga instalado cada entorno | `container` |
| `engine` | Nombre de un engine del catálogo | `default_engine` |
| `runtime` | Nombre de un runtime de ese engine. Solo si hace falta uno concreto | `defaults[isolation]` del engine |

### Resolución (determinista)

1. Nivel efectivo = el mayor entre `execution.isolation` del contrato y `delegation.execution.min_isolation` del agente.
2. Engine = `execution.engine` del contrato o `default_engine`. Debe estar en `delegation.execution.engines` del agente si el agente restringe engines.
3. Runtime = `execution.runtime` del contrato o `defaults[nivel efectivo]` del engine.
4. El nivel del runtime debe ser **mayor o igual** que el nivel efectivo.

**Nunca hay degradación:** si no se puede satisfacer el nivel, no se elige un runtime más débil ni otro engine. Tampoco se reintenta en otro sitio.

### Validación y disponibilidad

Dos clases de fallo, con tratamiento distinto para que un problema del entorno no tumbe todo el sistema:

| Fallo | Ejemplos | Cuándo se detecta | Efecto |
|---|---|---|---|
| **Error de configuración** (estático) | Engine o runtime inexistente en el catálogo, runtime por debajo del nivel, engine no permitido al agente, `artifacts: volume` en un engine remoto | Al arrancar y en CI | El contrato es inválido; **impide el arranque** (regla general de F-002) |
| **Entorno no disponible** (dinámico) | Engine inalcanzable, runtime no registrado en el daemon (`docker info`), versión de Engine insuficiente | Al arrancar, periódicamente y al delegar | El tipo de subagente queda **no disponible**: se retira del enum de `delegate_task`, se registra y se emite una métrica. El resto de tipos sigue funcionando |

- `delegation.execution.on_unavailable: disable | fail` (por defecto `disable`). Con `fail`, un entorno no disponible impide el arranque.
- Si el entorno falla con una tarea en curso, la tarea termina con estado `environment_unavailable` y motivo explícito.
- Cuando el entorno vuelve a estar disponible, el tipo se reincorpora al enum en la siguiente comprobación.

### Claves bloqueadas

`execution` se añade a las claves que ningún contrato puede debilitar:

- El agente puede subir el nivel mínimo (`min_isolation`) y restringir los engines (`engines`). Un contrato no puede bajarlos.
- El modelo no ve ni elige engine ni runtime: siguen fuera del schema de `delegate_task` (F-003).

### Interfaz `ExecutionBackend`

El runner usa siempre esta interfaz, aunque hoy solo exista `docker`:

| Operación | Función |
|---|---|
| `probe(engine)` | Comprueba la disponibilidad y los runtimes registrados |
| `prepare(task)` | Crea el almacenamiento de artefactos de la tarea |
| `create(task, spec)` | Crea el sandbox con imagen, runtime, límites, red, montajes y etiquetas |
| `exec(sandbox, cmd)` | Ejecuta una tool y devuelve su salida; no interactivo |
| `collect(task)` | Recoge `/output` con el sandbox ya detenido |
| `destroy(sandbox)` | Elimina el sandbox y sus recursos asociados |
| `list_managed(engine)` | Lista los sandboxes con `dockerai.managed=1`, para el reaper |

Si upstream ya tiene una abstracción equivalente en sus backends de terminal, se reutiliza en lugar de crear una nueva (ver [validación inicial](procedure/07-validacion-inicial.md)).

### Requisitos para un backend futuro

Un backend nuevo (por ejemplo, Docker Sandboxes `sbx` o un sandbox en la nube) solo se acepta si cumple todo lo siguiente:

1. Ejecución de comandos **no interactiva y programable**, compatible con el bucle en el agente ([ADR-0002 de DOckerAI](https://github.com/Ascass0/DOckerAI/blob/main/docs/decisions/0002-bucle-del-subagente-en-el-agente.md)).
2. Creación y destrucción **efímeras por tarea**.
3. Listado de instancias gestionadas, para el reaper.
4. `/input` en solo lectura y `/output` recogible tras la ejecución.
5. Red sin salida (`none`) real, y perfiles de red controlados por el runner.
6. Límites de CPU, memoria, procesos y tiempo.
7. Control desde el contenedor del agente sin más privilegio del que da hoy el proxy del socket.
8. Un nivel de aislamiento declarable en la escala de F-010.

Estado de `sbx` frente a esta lista, según su documentación oficial (noviembre de 2026):

| Requisito | Estado |
|---|---|
| 1 | Existe `sbx exec`. La documentación solo lo muestra en modo interactivo (`-it`) y menciona uso en CI y sin interfaz, sin detallarlo. **No confirmado** |
| 2 | `sbx create`, `sbx rm` y `sbx run --rm`. Por defecto los sandboxes persisten hasta `sbx rm`. **Parcial** |
| 3 | `sbx ls`. No se documentan etiquetas propias. **Parcial** |
| 4 | Workspace opcional, en modo directo, clon o sin montaje; `sbx cp`. **Por adaptar** |
| 5 | Política de red con denegación por defecto, UDP e ICMP bloqueados. **Sí** |
| 6 | No se documentan flags de CPU ni de memoria. **No confirmado** |
| 7 | Es una CLI del host; en Linux requiere KVM y acceso a `/dev/kvm`. **No** desde un contenedor con proxy del socket |
| 8 | MicroVM con hipervisor: nivel `vm`. **Sí** |

Conclusión: hoy `sbx` no cumple los requisitos 1, 6 y 7. La interfaz deja la puerta abierta, y la decisión se revisa cuando cambie su documentación.

### Tests

- Sin flag o sin catálogo, el comportamiento y las llamadas a Docker son idénticos a F-001.
- La resolución elige el runtime esperado para cada combinación de contrato, agente y catálogo.
- Un runtime por debajo del nivel efectivo invalida el contrato.
- Un runtime no registrado deja el tipo no disponible y no degrada.
- El reaper limpia en todos los engines.
- La transferencia de artefactos aplica `max_size`.
