# Procedimiento 03 · Añadir un cambio al fork

**Cuándo:** se necesita una modificación en el core de Hermes.

## Pasos

1. **Justificar** que no puede hacerse con plugin, skill o config en DOckerAI. Si puede, no va al fork.
2. **Comprobar upstream:** que no exista ya, ni esté en un PR o issue abierto. Valorar si conviene proponerlo upstream.
3. **Asignar un ID** `F-0xx` y crear su entrada en `FORK_CHANGES.md` con estado `propuesto`.
4. **Especificar** en una spec `fork/docs/specs/F-0xx-<slug>.md` (plantilla de spec de la metodología: comportamiento, flag, modos de fallo, criterios `AC-NN` y diferencia con upstream) y añadirla al índice de [02 · Cambios sobre upstream](../02-cambios-sobre-upstream.md).
5. **Definir la medición** antes de implementar:
   - Tests en el fork (¿funciona?).
   - Evals en DOckerAI (¿mejora?), con la métrica esperada.
6. **Implementar** detrás del flag, con el flag desactivado por defecto. Minimizar el número de ficheros de upstream tocados; preferir código nuevo en módulos propios.
7. **Actualizar** el [mapa de rutas](../06-mapa-de-rutas.md) (`modified`).
8. **Verificar:** CI del fork, evals del mecanismo y evals de DOckerAI con y sin el flag.
9. **Activar** en DOckerAI solo si los evals muestran mejora o, como mínimo, ninguna regresión cuando el cambio es necesario.
10. **Estado** `activo` en `FORK_CHANGES.md`.
