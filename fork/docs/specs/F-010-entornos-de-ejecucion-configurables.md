# F-010 · Entornos de ejecución configurables

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: ADR-006
- Sustituye a: —
- Seguridad: aislamiento del sandbox (nivel mínimo), datos sensibles (credenciales TLS de engines remotos), claves bloqueadas
- Enmienda 2026-12-24: prefijo `container-runner` y decisión sobre el bucle en el agente recogida en [ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md); no cambia el sentido de ningún criterio.

## Contexto

- F-001 crea los sandboxes en el engine local con el runtime por defecto del daemon.
- Algunos tipos de subagente necesitan más aislamiento (gVisor, Kata) o un nodo separado.

## Objetivo

- Quien despliega el fork decide dónde (engine) y con qué aislamiento (runtime) corre cada tipo de subagente, sin cambiar código y sin que el modelo intervenga.

## Fuera de alcance

- Backends distintos de `docker`: solo se aceptan si cumplen los [requisitos para un backend futuro](#requisitos-para-un-backend-futuro).
- Verificar que el nivel declarado de un runtime es correcto: responsabilidad del operador, comprobado por los evals de aislamiento.

## Comportamiento

- Flag: `delegation.execution.enabled` (por defecto `false`). Requiere F-001.
- Con el flag desactivado o sin catálogo, el sistema se comporta exactamente como F-001.

### Conceptos

| Concepto | Qué es | Quién lo define |
|---|---|---|
| **Backend** | Implementación de la interfaz `ExecutionBackend` que sabe crear, ejecutar y destruir sandboxes. Hoy solo existe `docker` | El fork |
| **Engine** | Un destino concreto de ese backend: el daemon local a través del proxy del socket, o un daemon remoto con TLS | El operador, en el catálogo |
| **Runtime** | Runtime OCI registrado en un engine (`runc`, `runsc`, `kata`…), con su nivel de aislamiento | El operador, en el catálogo |
| **Nivel de aislamiento** | Escala ordenada: `container` < `kernel` < `vm` | Fija, definida por el fork |

| Nivel | Significado | Ejemplo de runtime |
|---|---|---|
| `container` | Kernel del host compartido, con el hardening de F-001 | `runc` |
| `kernel` | Kernel en espacio de usuario entre el sandbox y el host | gVisor (`runsc`) |
| `vm` | Kernel propio, frontera de hipervisor | Kata Containers |

- El fork no asume qué runtimes hay instalados: el operador declara cada uno con su nivel.

### Catálogo de entornos

- Fichero declarado en `delegation.execution.catalog`. Si no existe, catálogo implícito equivalente a F-001:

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

- Ejemplo con más aislamiento (los runtimes deben estar registrados en el daemon de ese engine):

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

- Las credenciales TLS se referencian por variable de entorno, nunca con su valor.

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

- Nunca hay degradación: si no se puede satisfacer el nivel, no se elige un runtime más débil ni otro engine, ni se reintenta en otro sitio.

### Validación y disponibilidad

| Fallo | Ejemplos | Cuándo se detecta | Efecto |
|---|---|---|---|
| **Error de configuración** (estático) | Engine o runtime inexistente en el catálogo, runtime por debajo del nivel, engine no permitido al agente, `artifacts: volume` en un engine remoto | Al arrancar y en CI | El contrato es inválido; **impide el arranque** (regla general de F-002) |
| **Entorno no disponible** (dinámico) | Engine inalcanzable, runtime no registrado en el daemon (`docker info`), versión de Engine insuficiente | Al arrancar, periódicamente y al delegar | El tipo de subagente queda **no disponible**: se retira del enum de `delegate_task`, se registra y se emite una métrica. El resto de tipos sigue funcionando |

- `delegation.execution.on_unavailable: disable | fail` (por defecto `disable`). Con `fail`, un entorno no disponible impide el arranque.
- Si el entorno falla con una tarea en curso, la tarea termina con estado `environment_unavailable` y motivo explícito.
- Cuando el entorno vuelve a estar disponible, el tipo se reincorpora al enum en la siguiente comprobación.

### Claves bloqueadas

- `execution` se añade a las claves que ningún contrato puede debilitar (F-002).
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
| `list_managed(engine)` | Lista los sandboxes con `container-runner.managed=1`, para el reaper |

- Si upstream ya tiene una abstracción equivalente en sus backends de terminal, se reutiliza en lugar de crear una nueva (ver [validación inicial](../procedure/07-validacion-inicial.md)).

### Requisitos para un backend futuro

Un backend nuevo (por ejemplo, Docker Sandboxes `sbx` o un sandbox en la nube) solo se acepta si cumple todo lo siguiente:

1. Ejecución de comandos **no interactiva y programable**, compatible con el bucle en el agente ([ADR-006](../producto/ADR-006-herramienta-de-seguridad-de-proposito-general.md)).
2. Creación y destrucción **efímeras por tarea**.
3. Listado de instancias gestionadas, para el reaper.
4. `/input` en solo lectura y `/output` recogible tras la ejecución.
5. Red sin salida (`none`) real, y perfiles de red controlados por el runner.
6. Límites de CPU, memoria, procesos y tiempo.
7. Control desde el contenedor del agente sin más privilegio del que da hoy el proxy del socket.
8. Un nivel de aislamiento declarable en la escala de F-010.

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Engine o runtime inexistente en el catálogo, engine no permitido o `artifacts: volume` en un engine remoto | Contrato inválido; impide el arranque | AC-03 |
| FM-02 | El runtime resuelto está por debajo del nivel efectivo | Contrato inválido; nunca se degrada | AC-03, AC-04 |
| FM-03 | Engine inalcanzable o runtime no registrado en el daemon | El tipo queda no disponible y sale del enum; el resto sigue | AC-05 |
| FM-04 | El entorno falla con una tarea en curso | La tarea termina con `environment_unavailable` y motivo | AC-07 |
| FM-05 | Un contrato baja `min_isolation` o amplía `engines` del agente | Contrato rechazado al arrancar | AC-08 |

## Criterios de aceptación

- **AC-01**: MIENTRAS `delegation.execution.enabled` sea `false` o no haya catálogo, el runner DEBE crear el sandbox con las mismas llamadas a Docker que F-001.
- **AC-02**: CUANDO se resuelve un contrato, el runner DEBE elegir el runtime esperado para cada combinación de contrato, agente y catálogo según la resolución determinista.
- **AC-03** [SEG]: SI el catálogo o el contrato tienen un error de configuración, ENTONCES el registro DEBE declarar el contrato inválido e impedir el arranque.
- **AC-04** [SEG]: SI ningún runtime satisface el nivel efectivo, ENTONCES el runner NO DEBE crear el sandbox con un runtime más débil ni en otro engine.
- **AC-05**: SI un engine está caído o un runtime no está registrado, ENTONCES el sistema DEBE retirar solo los tipos afectados del enum de `delegate_task`, registrarlo y emitir una métrica.
- **AC-06**: SI `on_unavailable` es `fail` y un entorno no está disponible, ENTONCES el sistema DEBE impedir el arranque.
- **AC-07**: SI el entorno falla con una tarea en curso, ENTONCES el runner DEBE terminarla con estado `environment_unavailable` y motivo explícito.
- **AC-08** [SEG]: SI un contrato está por debajo del `min_isolation` del agente o usa un engine no permitido, ENTONCES el registro DEBE rechazarlo al arrancar.
- **AC-09** [SEG]: CUANDO se crea el sandbox, su runtime real en `docker inspect` DEBE ser el resuelto.
- **AC-10**: CUANDO el reaper se ejecuta, DEBE limpiar los sandboxes gestionados en todos los engines del catálogo.
- **AC-11**: CUANDO el entorno vuelve a estar disponible, el sistema DEBE reincorporar el tipo al enum en la siguiente comprobación.

## Notas

| Criterio | Eval ([mecanismo](../04-medicion-y-ci.md#evals-del-mecanismo)) |
|---|---|
| AC-01 | Entorno por defecto |
| AC-04 | Sin degradación |
| AC-05 | Disponibilidad |
| AC-08 | Nivel mínimo |
| AC-09 | Runtime |
| AC-10 | Reaper, Engine remoto |

Estado de `sbx` frente a los requisitos de backend, según su documentación oficial (noviembre de 2026):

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

- Conclusión: hoy `sbx` no cumple los requisitos 1, 6 y 7. La decisión se revisa cuando cambie su documentación.
- Extensión propuesta (borrador, no cambia esta spec hasta aprobarse): columna «compatible con `controlled`» por runtime, verificada por evals de aislamiento ([F-011](F-011-red-con-egreso-controlado.md)).