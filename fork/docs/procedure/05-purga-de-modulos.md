# Procedimiento 05 · Purga de módulos

**Cuándo:** el runner y los contratos están estables y la imagen slim ya existe.

## Pasos

1. **Elegir un área** de la lista de candidatos de [07 · Purga](../07-purga.md).
2. **Analizar dependencias:** generar el grafo de imports y confirmar que ningún código mantenido importa el área.
3. **Revisar la cobertura:** identificar los tests del área (se eliminan) y los tests que la usan de forma indirecta (deben seguir pasando).
4. **Eliminar** en la rama `purge/<area>`: código, tests, configuración, extras y documentación del área.
5. **Verificar:** CI completa y evals del mecanismo. Cada proyecto consumidor ejecuta sus evals al actualizar.
6. **Actualizar** el mapa de rutas (`removed`) y `FORK_CHANGES.md`.
7. **Un PR por área.** Nunca varias áreas en el mismo PR.

## Criterio de parada

Si eliminar un área exige modificar varias rutas `kept`, se para: el coste de mantener esas modificaciones frente a upstream puede superar el beneficio de la purga. El área se marca como `excluded-from-image` en lugar de eliminarse.
