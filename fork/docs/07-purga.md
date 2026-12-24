# 07 · Purga

## Principio

La purga es lo último. Borrar código pronto convierte cada fix de upstream en un conflicto de merge, y elimina la red de seguridad de los tests justo cuando más falta hace.

## Orden

1. Primero la **imagen slim** (F-009): reduce el tamaño y el arranque sin tocar el repo.
2. Después, la purga del repo, cuando el runner y los contratos estén estables.

## Candidatos

Se juzgan por su valor para el [objetivo](01-objetivo-y-alcance.md): se elimina lo que no hace el entorno más optimizado, robusto o funcional para los proyectos consumidores. A confirmar con el grafo de imports:

- Adaptadores de plataformas de mensajería.
- Voz, audio y TTS.
- Desktop y Webapp.
- Backends de terminal no usados (Modal, SSH).
- Skills empaquetadas ajenas a la búsqueda de vulnerabilidades y al trabajo con código.
- Bot Screen.

El navegador no es candidato: sirve para analizar aplicaciones web. Ninguna spec controla todavía su red.

Los entornos de RL y benchmark se evalúan aparte: pueden ser útiles para los evals.

## Método

- Guiado por el **grafo de imports** y la **cobertura de tests**, nunca carpeta a carpeta a mano.
- Un área por PR, con los tests en verde en cada paso.
- Cada área eliminada se marca como `removed` en el [mapa de rutas](06-mapa-de-rutas.md).

Procedimiento: [05 · Purga de módulos](procedure/05-purga-de-modulos.md).
