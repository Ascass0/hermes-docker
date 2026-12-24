# Procedimiento 06 · Publicación de imagen

**Cuándo:** nueva versión del fork, sincronización con upstream o fix de seguridad.

## Pasos

1. **Versión** con SemVer propio y la base de upstream en los metadatos (por ejemplo, `1.4.0+upstream.<commit>`).
2. **Construcción** multi-arquitectura (amd64 y arm64, según lo que necesiten los proyectos consumidores).
3. **Verificación** sobre la imagen construida, no sobre el código: CI y evals del mecanismo; publicar depende solo de ellos ([04](../04-medicion-y-ci.md#criterio-de-publicación)).
4. **SBOM e informe de licencias**; escaneo de vulnerabilidades.
5. **Publicación** en el registro, con tag de versión. El consumo siempre se hace por **digest**.
6. **Notas de la versión:** cambios F-xxx, sincronizaciones, fixes de seguridad e incompatibilidades de la interfaz pública.
7. **Actualización:** cada proyecto consumidor cambia el digest y ejecuta sus evals.
