"""Command line of the Docker socket proxy (F-001 AC-14; ADR-005).

``python -m tools.container_runner.socket_proxy --listen /run/container-runner/proxy.sock --upstream /var/run/docker.sock``
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading

from tools.container_runner.socket_proxy.server import ProxyConfigError, ProxySettings, SocketProxyServer

log = logging.getLogger("container_runner.socket_proxy")


def _octal_mode(value: str) -> int:
    try:
        return int(value, 8)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("mode must be octal, such as 0660") from exc


def parse_settings(argv: list[str] | None = None) -> ProxySettings:
    """Build the proxy settings from the command line."""
    parser = argparse.ArgumentParser(prog="python -m tools.container_runner.socket_proxy",
                                     description="Allow-list proxy of the Docker socket (ADR-005).")
    parser.add_argument("--listen", required=True, help="Unix socket the proxy creates and listens on")
    parser.add_argument("--upstream", default="/var/run/docker.sock", help="Unix socket of the Docker daemon")
    parser.add_argument("--mode", type=_octal_mode, default=0o660, help="permissions of the listen socket")
    parser.add_argument("--max-connections", type=int, default=64, help="simultaneous connections")
    parser.add_argument("--header-timeout", type=float, default=10.0, help="seconds to read a request")
    args = parser.parse_args(argv)
    return ProxySettings(listen_path=args.listen, upstream_path=args.upstream, mode=args.mode,
                         max_connections=args.max_connections, header_timeout=args.header_timeout)


def main(argv: list[str] | None = None) -> int:
    """Run the proxy until SIGTERM or SIGINT; returns the process exit code."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        server = SocketProxyServer(parse_settings(argv))
    except (ProxyConfigError, OSError) as exc:
        log.error("socket proxy cannot start: %s", exc)
        return 2

    def stop(signum: int, _frame: object) -> None:
        log.info("socket proxy stopping on signal %d", signum)
        threading.Thread(target=server.shutdown, daemon=True).start()  # shutdown blocks serve_forever's thread

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with server:
        log.info("socket proxy listening on %s", server.settings.listen_path)
        server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
