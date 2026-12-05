#!/usr/bin/env bash
# Evals del fork con Docker real (tests/fork/evals). Fuera del gate de commands.test.
# scripts/run_tests.sh lanza pytest con `env -i` y una lista blanca de variables, así que
# FORK_EVALS no le llega: este lanzador usa el mismo entorno de pruebas sin ese filtro.
# FORK_EVAL_IMAGE (opcional): imagen `<nombre>@sha256:<digest>` con bash; si no, se busca una local.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

export FORK_EVALS=1
exec scripts/run-in-hermes-env bash -c 'exec "$__HERMES_TEST_PYTHON" -m pytest tests/fork/evals -q -p no:cacheprovider -rs "$@"' _ "$@"
