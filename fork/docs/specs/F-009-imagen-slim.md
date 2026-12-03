# F-009 · Imagen slim

- Estado: aprobada
- Fecha: 2026-12-03
- Formato: compacto
- ADRs: —
- Sustituye a: —
- Seguridad: cadena de suministro (procedencia de la imagen), privilegios del contenedor

## Contexto

- El `Dockerfile` de upstream instala Chromium, ffmpeg y todos los extras.
- Obstáculo: el script de build de upstream exige que existan los frontends (TUI y dashboard) ([informe de validación](../validation-report.md#42-enganches-por-cambio)).

## Objetivo

- La imagen del agente lleva solo lo que el fork usa y se publica por digest con su procedencia.

## Fuera de alcance

- Eliminar código del repositorio: es la [purga](../07-purga.md).

## Comportamiento

- Dockerfile propio que reutiliza `docker/`.
- Solo los extras necesarios: sin plataformas de mensajería, voz, TTS, desktop, webapp ni backends no usados.
- Chromium solo si algún caso de uso lo requiere.
- Se mantiene el entrypoint con s6-overlay y la bajada de privilegios de upstream.
- Se publica con digest y metadatos de procedencia ([procedimiento 06](../procedure/06-publicacion-de-imagen.md)).

## Modos de fallo

| ID | Causa | Respuesta (estado seguro) | Cubierto por |
|---|---|---|---|
| FM-01 | Falta la procedencia de la imagen | No se publica | AC-03 |

## Criterios de aceptación

- **AC-01**: CUANDO se construye la imagen, NO DEBE contener plataformas de mensajería, voz, TTS, desktop, webapp ni backends no usados.
- **AC-02** [SEG]: CUANDO arranca el contenedor, el entrypoint con s6-overlay DEBE bajar privilegios como en upstream.
- **AC-03** [SEG]: CUANDO se publica, la imagen DEBE referenciarse por digest y llevar metadatos de procedencia.

## Notas

- Chromium entra solo con un caso de uso que lo justifique.
