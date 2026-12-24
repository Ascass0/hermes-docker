# Procedimiento 03 · Añadir un cambio al fork

**Cuándo:** se necesita un mecanismo genérico. Lo concreto de un caso de uso va en el proyecto consumidor.

## Pasos

1. **Justificar** que es genérico y dónde va: fuera del core (plugin, skill o config) si es posible; si toca el core, por qué no hay otra vía.
2. **Comprobar upstream:** que no exista ya, ni esté en un PR o issue abierto. Valorar si conviene proponerlo upstream.
3. **Asignar un ID** `F-0xx` y crear su entrada en `FORK_CHANGES.md` con estado `propuesto`.
4. **Especificar** en una spec `fork/docs/specs/F-0xx-<slug>.md` (plantilla de spec de la metodología: comportamiento, flag, modos de fallo, criterios `AC-NN` y diferencia con upstream) y añadirla al índice de [02 · Cambios sobre upstream](../02-cambios-sobre-upstream.md).
5. **Definir la medición** antes de implementar:
   - Tests (¿funciona?).
   - Evals del mecanismo, con la métrica esperada.
6. **Implementar** detrás del flag, con el flag desactivado por defecto. Minimizar el número de ficheros de upstream tocados; preferir código nuevo en módulos propios.
7. **Actualizar** el [mapa de rutas](../06-mapa-de-rutas.md) (`modified`).
8. **Verificar:** CI del fork y evals del mecanismo, con y sin el flag.
9. **Activación:** cada proyecto consumidor activa el flag tras ejecutar sus evals.
10. **Estado** `activo` en `FORK_CHANGES.md`.
