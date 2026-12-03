# Procedimiento 07 · Validación inicial

**Cuándo:** antes de cualquier otro trabajo en el fork.
**Objetivo:** confirmar o descartar la suposición de mayor riesgo del proyecto.

## Suposición

`delegate_task` puede lanzar un contenedor efímero por tarea apoyándose en `register_task_env_overrides()` y en el backend Docker existente, sin reescribir el bucle de delegación.

## Pasos

1. **Fork** del repo oficial y CI con los tests de upstream en verde. Fijar el commit base.
2. **Localizar** en el código:
   - La implementación de `delegate_task`.
   - Cómo crea un subagente su entorno de ejecución y cómo hereda el contenedor del padre.
   - `register_task_env_overrides()` y su uso en los entornos de RL y benchmark.
   - El backend Docker de terminal: creación, reutilización por etiquetas, limpieza y reaper.
   - Cómo se construye el schema de las tools y cómo se filtran los toolsets.
   - Cómo se cargan y se arrancan los servidores MCP.
   - Para F-010:
     - Cómo invoca upstream a Docker: binario CLI (`HERMES_DOCKER_BINARY`) o SDK, y si respeta `DOCKER_HOST` por invocación.
     - Si `docker_extra_args` permite pasar `--runtime` por tarea o solo de forma global.
     - Si la abstracción de backends de terminal de upstream (`local`, `docker`, `ssh`, `modal`, `daytona`, `vercel_sandbox` y los backends de plugin como `singularity` o `sprites`) sirve como `ExecutionBackend`, y si un backend futuro podría ser un plugin en lugar de código del fork.
   - Para F-011 a F-015 ([10](../10-uso-mixto-ciberseguridad.md)):
     - Si upstream tiene un mecanismo de aprobación de comandos y si puede alimentarse desde el contrato (F-012).
     - Si Hermes permite fijar argumentos de tools MCP por configuración; si es así, F-014 se descarta.
     - Si `--network container:<pasarela>` aplica las reglas de la pasarela al tráfico del sandbox con `runc`, `runsc` y `kata` (F-011); si no, la alternativa es una red `--internal`.
     - Si `docker pause` congela el sandbox con `runsc` y `kata` (F-013).
     - Dónde vive el estado del engagement y el log de auditoría para que el contenedor del agente no pueda escribirlos (F-013, F-015).
3. **Prototipo mínimo** detrás de un flag: una delegación que crea un contenedor con una imagen distinta, ejecuta un comando y lo elimina al terminar.
   - Repetirlo con `--runtime=runsc` (gVisor) y, si el host tiene KVM, con Kata (`io.containerd.kata.v2`). Comprobar en cada caso `docker exec`, el volumen con nombre con `volume-subpath`, `--read-only` y `--network none`. La documentación de Kata no describe el comportamiento de `docker exec`: hay que verificarlo.
4. **Evaluar** el tamaño real del cambio: ficheros de upstream que hay que tocar y riesgo de conflicto.
5. **Rellenar** el primer borrador del [mapa de rutas](../06-mapa-de-rutas.md) y de `FORK_CHANGES.md`.

## Resultados posibles

| Resultado | Siguiente paso |
|---|---|
| El cambio es localizado | Continuar con F-001 a F-008 según la hoja de ruta |
| Exige tocar el bucle de delegación | Reestimar el tamaño del fork y decidir de nuevo antes de continuar |
| No es viable sobre el backend existente | Diseñar el runner como módulo propio que sustituye la creación de entorno de los subagentes |
| Un runtime alternativo no soporta `docker exec` o los montajes | Ese runtime no se declara en el catálogo; F-010 sigue siendo válido con los demás |

## Entregable

Un informe breve (`docs/validation-report.md` en el fork) con los hallazgos, las rutas implicadas y la decisión.
