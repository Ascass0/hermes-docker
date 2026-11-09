# Procedimiento 06 · Publicación de imagen

**Cuándo:** nueva versión del fork, sincronización con upstream o fix de seguridad.

## Pasos

1. **Versión** con SemVer propio y la base de upstream en los metadatos (por ejemplo, `1.4.0+upstream.<commit>`).
2. **Construcción** multi-arquitectura (amd64 y arm64, si DOckerAI lo necesita).
3. **Verificación** sobre la imagen construida, no sobre el código: CI, evals del mecanismo y evals de DOckerAI.
4. **SBOM e informe de licencias**; escaneo de vulnerabilidades.
5. **Publicación** en el registro, con tag de versión. El consumo siempre se hace por **digest**.
6. **Notas de la versión:** cambios F-xxx, sincronizaciones y fixes de seguridad incluidos.
7. **Actualizar DOckerAI** con un PR que cambia el digest y ejecuta sus evals.
