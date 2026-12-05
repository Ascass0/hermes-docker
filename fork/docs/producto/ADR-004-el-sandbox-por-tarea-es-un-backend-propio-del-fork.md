# ADR-004 · El sandbox por tarea es un backend propio del fork

- Estado: aceptado
- Fecha: 2026-12-05
- Categoría: producto
- Formato: compacto

## Contexto

- F-001 necesita un contenedor por tarea con imagen por digest, etiquetas `dockerai.*`, montajes solo del contrato y sin secretos en el entorno ([spec](../specs/F-001-runner-de-contenedores-efimeros.md)).
- La validación inicial probó la alternativa A (reutilizar `DockerEnvironment` de upstream con un override de imagen y una política `TERMINAL_*` por hijo) y descubrió varios límites ([informe, sección 5](../validation-report.md#5-prototipo-mínimo-paso-3)).
- Con A, el backend de upstream añade por su cuenta una sonda de cgroup sin etiquetar, binds de `~/.hermes`, passthrough de entorno en cada `exec`, reclamo por inactividad global, etiquetas y nombre fijos, y no admite `DOCKER_HOST` ni `--runtime` por tarea.

## Decisión

1. El runner de F-001 DEBE crear y ejecutar el sandbox con un backend propio derivado de `BaseEnvironment`, en `tools/container_runner/`.
2. La delegación DEBE usarlo mediante los dos enganches de `_ChildRun` (`seed_workspace` para crear y `cleanup` para destruir), sin tocar el bucle de delegación.
3. El runner DEBE validar los argumentos de `docker run` antes de crear el contenedor y verificar después el contenedor real con `docker inspect`; si algo no se cumple, DEBE eliminarlo y fallar la tarea.
4. El backend NO DEBE depender de internos privados de `DockerEnvironment` (`_creation_locks`, `_resolve_container_task_id`, `_resolve_passthrough_env`).
5. La interfaz DEBE dejar a F-010 la resolución de engine y runtime; F-001 usa el engine local.

## Rechazado

- Alternativa A (reutilizar `DockerEnvironment`): funciona solo con fallo cerrado ante configuraciones habituales y queda acoplada a internos privados que cambian con upstream (`tools/environments/docker.py`, riesgo de conflicto alto).
- Verificar solo después de crear, como el prototipo: el contenedor ya ejecutó el init de sesión de upstream antes de comprobarse.

## Consecuencias

- **+** Control directo de montajes, entorno, etiquetas, nombre, runtime y engine.
- **+** Menos ficheros de upstream tocados: ninguno en `tools/environments/`.
- **+** Base de `ExecutionBackend` para F-010.
- **−** Más código propio que mantener.
- **riesgo** `BaseEnvironment` cambia a menudo (67 commits en 90 días) → un test de contrato de la interfaz en `tests/fork/` y revisión de cada sincronización.
- **riesgo** La verificación posterior del prototipo deja de ser la única defensa → se conserva como defensa en profundidad.

## Impone

- [criterio] `revisor-upstream`: ningún cambio en `tools/environments/docker.py` para F-001.
- [criterio] `revisor-seguridad`: el backend valida antes de crear y verifica después.
- [script] `tests/fork/`: test del contrato de `BaseEnvironment` que usa el backend.
