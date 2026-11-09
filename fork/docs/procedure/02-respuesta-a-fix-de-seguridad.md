# Procedimiento 02 · Respuesta a un fix de seguridad

**Cuándo:** el job de CI detecta un commit de seguridad en una ruta mantenida, o se publica un aviso de seguridad de Hermes.
**Prioridad:** máxima. No se espera a la sincronización periódica.

## Pasos

1. **Aviso automático** con el commit, las rutas y el aviso asociado, si existe.
2. **Evaluar la exposición**
   - ¿Afecta a una ruta `kept` o `modified`?
   - ¿Afecta a la configuración de DOckerAI (puertos expuestos, dashboard, API server, MCPs)?
3. **Port aislado:** rama `security/<id>`, solo con el fix, sin mezclarlo con otros cambios.
4. **Verificación:** CI completa y evals del mecanismo. Los evals de DOckerAI pueden ejecutarse después del despliegue si el riesgo lo justifica.
5. **Publicación** de una imagen de parche ([procedimiento 06](06-publicacion-de-imagen.md)).
6. **Despliegue** en DOckerAI actualizando el digest.
7. **Registro** en `FORK_CHANGES.md` y en las notas de la versión.

## Si el fix entra en conflicto con un F-xxx

El fix tiene prioridad. Se adapta el F-xxx, o se desactiva su flag hasta adaptarlo.
