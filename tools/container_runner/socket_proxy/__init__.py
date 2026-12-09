"""Docker socket proxy of the container runner (F-001 AC-13, AC-14; ADR-005).

An allow-list proxy of the Docker socket: ``request`` parses strictly, ``policy`` decides, ``daemon``
looks up ownership, ``pump`` relays streams and ``server`` ties them together on a Unix socket.
"""
