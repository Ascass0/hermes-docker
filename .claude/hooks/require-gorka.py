#!/usr/bin/env python3
"""PreToolUse hook (hermes-docker): human approval before merging sync/* or security/*.

Asks for confirmation when Claude runs ``mth integrate`` or ``mth hotfix finish``
on a top-level ``sync/`` or ``security/`` branch. Child branches integrate into
their parent freely; the merge into development/main is the supervised step.

Unlike the methodology guard, this hook is a supervision control: if it fails it
asks (fail-safe) instead of letting the command through.
"""
import json
import re
import subprocess
import sys

SUPERVISED = re.compile(r"^(sync|security)/[a-z0-9]+(?:-[a-z0-9]+)*$")  # top-level only (children use --)
MERGING = re.compile(r"(mth\.py[\"']?|\$MTH|\bmth)\s+(integrate|hotfix\s+finish)\b")


def decision(kind: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": kind,
                                             "permissionDecisionReason": reason}}))


def main() -> int:
    try:
        event = json.loads(sys.stdin.read() or "{}")
        command = event.get("tool_input", {}).get("command", "")
        if not MERGING.search(command):
            return 0
        branch = subprocess.run(["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
                                cwd=event.get("cwd") or ".", capture_output=True, text=True).stdout.strip()
        if SUPERVISED.match(branch):
            decision("ask", f"La rama {branch} se integra solo con aprobación de Gorka "
                            "(política de upstream del fork). Revisa el PR antes de aceptar.")
    except Exception as exc:  # noqa: BLE001 — supervision control: fail-safe, ask.
        decision("ask", f"Hook de supervisión no disponible ({exc}): confirma manualmente.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
