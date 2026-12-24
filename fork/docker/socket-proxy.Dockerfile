# Docker socket proxy of the container runner (F-001 AC-13/AC-14, ADR-005 decisions 5-6).
# Build context: repository root. Only the modules the proxy needs are copied.
FROM python@sha256:930e1abba7c4e8f96ed93e8012c35d174d7732752731bbd5e8e757d7ec6f3966

ARG PROXY_UID=10001
ARG PROXY_GID=10001
RUN groupadd --gid ${PROXY_GID} container-runner-proxy \
 && useradd --uid ${PROXY_UID} --gid ${PROXY_GID} --no-create-home --shell /usr/sbin/nologin container-runner-proxy \
 && mkdir -p /run/container-runner && chown ${PROXY_UID}:${PROXY_GID} /run/container-runner

WORKDIR /app
COPY tools/__init__.py tools/__init__.py
COPY tools/container_runner/__init__.py \
     tools/container_runner/capacity.py \
     tools/container_runner/config.py \
     tools/container_runner/contract.py \
     tools/container_runner/docker_args.py \
     tools/container_runner/labels.py \
     tools/container_runner/verify.py \
     tools/container_runner/
COPY tools/container_runner/socket_proxy/ tools/container_runner/socket_proxy/

ENV PYTHONPATH=/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER ${PROXY_UID}:${PROXY_GID}

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python","-c","import socket;s=socket.socket(socket.AF_UNIX);s.settimeout(2);s.connect('/run/container-runner/proxy.sock')"]

ENTRYPOINT ["python","-m","tools.container_runner.socket_proxy"]
CMD ["--listen","/run/container-runner/proxy.sock","--upstream","/var/run/docker-upstream.sock"]
