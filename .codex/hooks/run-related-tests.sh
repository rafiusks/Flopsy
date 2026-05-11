#!/usr/bin/env bash
# PostToolUse hook: map an edited file to the smallest useful related test set.
# Silent when there is no mapping or no failures. The Codex hook adapter passes
# the edited file path as argv[1].

set -uo pipefail

ROOT="/Users/rafael/Code/Flopsy"
file="${1:-${CODEX_FILE_PATH:-}}"
[ -z "$file" ] && exit 0

backend_tests=""
frontend_tests=()

case "$file" in
  */backend/flopsy/api/chat_routes.py)          backend_tests="tests/test_chat_routes.py tests/test_chat_discover.py" ;;
  */backend/flopsy/api/deps.py)                 backend_tests="tests/test_app_factory.py tests/test_library.py" ;;
  */backend/flopsy/api/gallery_paths.py)        backend_tests="tests/test_generation_services.py tests/test_app_factory.py" ;;
  */backend/flopsy/api/gallery_routes.py)       backend_tests="tests/test_generation_services.py tests/test_app_factory.py" ;;
  */backend/flopsy/api/generation_routes.py)    backend_tests="tests/test_generation_services.py tests/test_app_factory.py" ;;
  */backend/flopsy/api/library_routes.py)       backend_tests="tests/test_library.py tests/test_library_state.py" ;;
  */backend/flopsy/api/model_control_routes.py) backend_tests="tests/test_model_load_touch.py tests/test_app_factory.py" ;;
  */backend/flopsy/api/model_routes.py)         backend_tests="tests/test_discover_endpoint.py tests/test_examples_endpoint.py tests/test_readme_endpoint.py tests/test_local_models_extended.py tests/test_remote_model_info_fields.py tests/test_civitai_list_popular.py tests/test_hf_list_popular.py" ;;
  */backend/flopsy/api/postprocess_routes.py)   backend_tests="tests/test_job_queue_handlers.py tests/test_app_factory.py" ;;
  */backend/flopsy/api/queue_routes.py)         backend_tests="tests/test_job_queue_handlers.py tests/test_app_factory.py" ;;
  */backend/flopsy/api/realtime_routes.py)      backend_tests="tests/test_websocket.py tests/test_chat_routes.py" ;;
  */backend/flopsy/api/schemas.py)              backend_tests="tests/test_app_factory.py tests/test_generation_services.py tests/test_job_queue_handlers.py tests/test_library.py" ;;
  */backend/flopsy/api/system_routes.py)        backend_tests="tests/test_app_factory.py tests/test_hardware.py" ;;
  */backend/flopsy/library.py)                  backend_tests="tests/test_library.py tests/test_library_state.py" ;;
  */backend/flopsy/engine.py)                   backend_tests="tests/test_engine.py" ;;
  */backend/flopsy/utils.py)                    backend_tests="tests/test_utils.py" ;;
  */backend/flopsy/backend_diffusers.py)        backend_tests="tests/test_backend_diffusers.py" ;;
  */backend/flopsy/backend_mlx.py)              backend_tests="tests/test_backend_mlx.py" ;;
  */backend/flopsy/llm_server.py)               backend_tests="tests/test_llm_server.py tests/test_chat_routes.py" ;;
  */backend/flopsy/hardware.py)                 backend_tests="tests/test_hardware.py" ;;
  */backend/flopsy/log_stream.py)               backend_tests="tests/test_log_stream.py" ;;
  */backend/flopsy/sources.py)                  backend_tests="tests/test_civitai_list_popular.py tests/test_hf_list_popular.py tests/test_discover_endpoint.py tests/test_remote_model_info_fields.py tests/test_local_models_extended.py" ;;
  */backend/flopsy/server.py)                   backend_tests="tests/test_app_factory.py" ;;
  */backend/tests/test_*.py)                    backend_tests="$(basename "$file" | sed 's|^|tests/|')" ;;
  */src/lib/apiRequest.ts)                      frontend_tests=("src/lib/apiClients/apiClients.test.ts") ;;
  */src/lib/apiTypes.ts)                        frontend_tests=("src/lib/apiClients/apiClients.test.ts") ;;
  */src/lib/apiClients/*.ts)                    frontend_tests=("src/lib/apiClients/apiClients.test.ts") ;;
  */src/lib/generated/api-types.ts)             frontend_tests=("src/lib/apiClients/apiClients.test.ts") ;;
  */src/lib/generated/openapi.json)             frontend_tests=("src/lib/apiClients/apiClients.test.ts") ;;
  *) exit 0 ;;
esac

if [ -n "$backend_tests" ]; then
  cd "$ROOT/backend" || exit 0
  # shellcheck disable=SC2086
  .venv/bin/pytest $backend_tests -x -q --no-header 2>&1 | tail -20
  exit $?
fi

if [ "${#frontend_tests[@]}" -gt 0 ]; then
  cd "$ROOT" || exit 0
  npm run test:frontend -- "${frontend_tests[@]}" 2>&1 | tail -20
fi
