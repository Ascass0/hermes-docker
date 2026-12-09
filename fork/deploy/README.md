# Despliegue de referencia del proxy del socket

Ver ADR-005 y la «Segunda entrega» de F-001. Solo `socket-proxy` monta el socket del daemon; el agente comparte con él el volumen `dockerai-proxy` y habla con `proxy.sock`.

```sh
export DOCKER_GID=$(stat -c %g /var/run/docker.sock)
export HERMES_IMAGE=<imagen-del-agente>
# opcional: DOCKER_SOCKET=/ruta/al/socket-del-daemon
docker compose -f fork/deploy/compose.yaml up -d --build
```

Configuración del agente:

```yaml
delegation:
  container_runner:
    enabled: true
    docker_host: unix:///run/dockerai/proxy.sock
```

El proxy no tiene red, corre como usuario 10001, con sistema de ficheros de solo lectura y sin capacidades.
