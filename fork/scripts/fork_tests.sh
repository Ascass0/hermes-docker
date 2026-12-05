#!/usr/bin/env bash
# Gate de tests del fork (commands.test): subconjunto acotado de upstream más tests/fork.
# La suite completa de upstream tarda cerca de una hora; este subconjunto cubre delegación,
# backend Docker de terminal, toolsets y MCP con dobles (sin contenedores reales).
# Los evals con Docker real (tests/fork/evals) se omiten aquí: se lanzan con fork/scripts/fork_evals.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

export HERMES_HOME="${HERMES_HOME:-$HOME/hermes-dev-data}"
export HERMES_RUNTIME_DIR="${HERMES_RUNTIME_DIR:-$HERMES_HOME/tools}"

T=tests/tools
UPSTREAM_SUBSET=(
  $T/test_delegate.py $T/test_delegate_toolset_scope.py $T/test_delegate_composite_toolsets.py
  $T/test_delegate_timeout_cleanup.py $T/test_delegate_capacity_interrupt.py
  $T/test_delegate_batch_validation.py $T/test_delegation_backends.py
  $T/test_docker_environment.py $T/test_docker_session_isolation.py
  $T/test_docker_orphan_reaper_integration.py $T/test_docker_network_config.py
  $T/test_docker_teardown_drain.py $T/test_ensure_task_env.py $T/test_base_environment.py
  $T/test_terminal_sandbox_builder_dispatch.py $T/test_terminal_plugin_image_override.py
  $T/test_session_cwd_store.py $T/test_toolsets.py $T/test_toolset_distributions.py
  $T/test_registry.py $T/test_model_tools.py $T/test_mcp_tool.py $T/test_mcp_lazy_start.py
  $T/test_mcp_schema_cache.py $T/test_mcp_trust_gating.py $T/test_mcp_enabled_reader.py
  $T/test_mcp_result_size_limit.py tests/agent/test_terminal_env_registry.py
  tests/hermes_cli/test_mcp_tools_config.py
)

paths=()
for f in "${UPSTREAM_SUBSET[@]}"; do
  if [ -e "$f" ]; then paths+=("$f"); else echo "fork_tests: falta $f (upstream lo movió o lo borró)" >&2; exit 2; fi
done
if find tests/fork -name 'test_*.py' -print -quit 2>/dev/null | grep -q .; then
  paths+=(tests/fork)
fi

exec scripts/run_tests.sh "${paths[@]}" "$@"
