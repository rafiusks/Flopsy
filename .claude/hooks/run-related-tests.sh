#!/usr/bin/env bash
# PostToolUse hook: map an edited backend/flopsy/*.py file to its pytest module(s)
# and run only that subset. Silent when there's no mapping or no failures (tail
# -20 still surfaces summary line on success — caller sees PASSED count).
#
# CLAUDE_FILE_PATH is set by Claude Code for Edit/Write hook events.

set -u
file="${CLAUDE_FILE_PATH:-}"
[ -z "$file" ] && exit 0

case "$file" in
  */backend/flopsy/library.py)             tests="tests/test_library.py tests/test_library_state.py" ;;
  */backend/flopsy/engine.py)              tests="tests/test_engine.py" ;;
  */backend/flopsy/utils.py)               tests="tests/test_utils.py" ;;
  */backend/flopsy/backend_diffusers.py)   tests="tests/test_backend_diffusers.py" ;;
  */backend/flopsy/backend_mlx.py)         tests="tests/test_backend_mlx.py" ;;
  */backend/flopsy/llm_server.py)          tests="tests/test_llm_server.py tests/test_chat_routes.py" ;;
  */backend/flopsy/hardware.py)            tests="tests/test_hardware.py" ;;
  */backend/flopsy/log_stream.py)          tests="tests/test_log_stream.py" ;;
  */backend/flopsy/sources.py)             tests="tests/test_civitai_list_popular.py tests/test_hf_list_popular.py tests/test_discover_endpoint.py tests/test_remote_model_info_fields.py tests/test_local_models_extended.py" ;;
  */backend/flopsy/server.py)              tests="tests/test_websocket.py tests/test_chat_routes.py tests/test_examples_endpoint.py tests/test_readme_endpoint.py tests/test_model_load_touch.py tests/test_library_state.py" ;;
  */backend/tests/test_*.py)               tests="$(basename "$file" | sed 's|^|tests/|')" ;;
  *) exit 0 ;;
esac

cd /Users/rafael/Code/Flopsy/backend || exit 0
# shellcheck disable=SC2086
.venv/bin/pytest $tests -x -q --no-header 2>&1 | tail -20
