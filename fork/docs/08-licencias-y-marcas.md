# 08 · Licencias y marcas

> Esto no es asesoramiento legal. Para un uso comercial, que alguien cualificado revise las licencias de terceros.

## Hermes (MIT)

- Se conservan el aviso de copyright y el texto de la licencia en el repo y en toda distribución, incluidas las imágenes Docker.
- La MIT cubre el código, no las marcas. "Hermes", "Nous Research" y sus logos no están licenciados. El fork no se presenta como oficial.

## Dependencias

- Las dependencias tienen sus propias licencias. Publicar una imagen es redistribuirlas.
- La CI genera un SBOM de cada imagen y un informe de licencias.
- Una licencia nueva incompatible bloquea la publicación hasta revisarla.

## Mecanismos de la comunidad

- Revisar la licencia antes de copiar código.
- MIT, Apache 2.0 y BSD son compatibles con el fork.
- GPL y AGPL obligarían a cambiar la licencia del conjunto: no se integran sin una decisión explícita.
- El origen y la licencia se registran en `FORK_CHANGES.md`.

## Marca Docker

"Docker" es una marca registrada de Docker Inc. Aquí se usa para referirse a su software; antes de publicar o comercializar un nombre de producto que la incorpore, se revisa.
