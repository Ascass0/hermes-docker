"""The fork's own files do not mention the retired project name (ADR-006)."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OWN_PATHS = ("fork", "tests/fork", "tools/container_runner", ".claude", "FORK_CHANGES.md")
# Split so that this file does not match itself.
RETIRED = re.compile("docker" + r"[ _-]?" + "ai(?![a-z])", re.IGNORECASE)
# Historical records that are not rewritten.
EXCEPTIONS = {
    "fork/docs/producto/ADR-004-el-sandbox-por-tarea-es-un-backend-propio-del-fork.md",
    "fork/docs/producto/ADR-005-el-runner-solo-llega-a-docker-por-un-proxy-propio-del-socket.md",
    "fork/docs/validation-report.md",
}


def _mentions(path: str, text: str) -> list[str]:
    found = [f"{path}: in the path"] if RETIRED.search(path) else []
    found += [f"{path}:{number}: {line.strip()}" for number, line in enumerate(text.splitlines(), 1)
              if RETIRED.search(line)]
    return found


# unit: tests.fork.test_retired_names
def test_own_files_do_not_mention_the_retired_name():
    listed = subprocess.run(["git", "ls-files", "-z", "--", *OWN_PATHS], cwd=ROOT, check=True,
                            capture_output=True, text=True, timeout=60).stdout.split("\0")
    files = [name for name in listed if name and name not in EXCEPTIONS and (ROOT / name).is_file()]
    assert files, "git ls-files returned nothing"

    found = [hit for name in files
             for hit in _mentions(name, (ROOT / name).read_text(encoding="utf-8", errors="replace"))]

    assert not found, "\n".join(found)
