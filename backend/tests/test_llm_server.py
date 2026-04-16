"""Tests for LLMServer — llama-server subprocess management."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# find_llama_server_binary
# ---------------------------------------------------------------------------

def test_find_binary_returns_which_result():
    """shutil.which finds llama-server on PATH → return it."""
    from flopsy.llm_server import find_llama_server_binary

    with patch("shutil.which", return_value="/usr/local/bin/llama-server"):
        assert find_llama_server_binary() == Path("/usr/local/bin/llama-server")


def test_find_binary_homebrew_fallback(tmp_path: Path):
    """shutil.which fails → check Homebrew path."""
    from flopsy.llm_server import find_llama_server_binary

    homebrew = tmp_path / "llama-server"
    homebrew.touch()
    homebrew.chmod(0o755)

    with (
        patch("shutil.which", return_value=None),
        patch("flopsy.llm_server._HOMEBREW_PATH", homebrew),
    ):
        assert find_llama_server_binary() == homebrew


def test_find_binary_env_var_override(tmp_path: Path):
    """FLOPSY_LLAMA_SERVER env var takes precedence when set."""
    from flopsy.llm_server import find_llama_server_binary

    custom = tmp_path / "my-llama-server"
    custom.touch()
    custom.chmod(0o755)

    with patch.dict("os.environ", {"FLOPSY_LLAMA_SERVER": str(custom)}):
        result = find_llama_server_binary()
        assert result == custom


def test_find_binary_env_var_missing_file():
    """FLOPSY_LLAMA_SERVER points to non-existent file → return None."""
    from flopsy.llm_server import find_llama_server_binary

    with patch.dict("os.environ", {"FLOPSY_LLAMA_SERVER": "/nonexistent/llama-server"}):
        assert find_llama_server_binary() is None


def test_find_binary_returns_none_when_not_found():
    """Nothing on PATH, no Homebrew, no env var → None."""
    from flopsy.llm_server import find_llama_server_binary

    with (
        patch("shutil.which", return_value=None),
        patch("flopsy.llm_server._HOMEBREW_PATH", Path("/nonexistent/llama-server")),
        patch.dict("os.environ", {}, clear=True),
    ):
        assert find_llama_server_binary() is None


# ---------------------------------------------------------------------------
# LLMServer — init
# ---------------------------------------------------------------------------

def test_init_defaults(tmp_path: Path):
    """Default constructor sets expected host/port/ctx_size/gpu_layers."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path)
    assert s.host == "127.0.0.1"
    assert s.port == 18424
    assert s.ctx_size == 4096
    assert s.gpu_layers == 99
    assert s.binary_path is None
    assert s.models_dir == tmp_path


def test_init_generates_api_key(tmp_path: Path):
    """Each instance gets a unique API key."""
    from flopsy.llm_server import LLMServer

    s1 = LLMServer(models_dir=tmp_path)
    s2 = LLMServer(models_dir=tmp_path)
    assert isinstance(s1.api_key, str)
    assert len(s1.api_key) > 20
    assert s1.api_key != s2.api_key


def test_base_url(tmp_path: Path):
    """base_url property formats host and port."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, host="0.0.0.0", port=9999)
    assert s.base_url == "http://0.0.0.0:9999"


def test_is_running_false_when_no_process(tmp_path: Path):
    """is_running is False before start()."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path)
    assert s.is_running is False


def test_loaded_model_none_initially(tmp_path: Path):
    """loaded_model is None before any model is loaded."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path)
    assert s.loaded_model is None


# ---------------------------------------------------------------------------
# LLMServer — start / stop
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_process():
    """A mock asyncio subprocess that looks alive then terminable."""
    proc = AsyncMock()
    proc.returncode = None  # alive
    proc.stdout = AsyncMock()
    proc.stderr = AsyncMock()
    # readline returns empty bytes (EOF) to end the stream tasks quickly
    proc.stdout.readline = AsyncMock(return_value=b"")
    proc.stderr.readline = AsyncMock(return_value=b"")
    proc.wait = AsyncMock(return_value=0)
    proc.terminate = MagicMock()
    proc.kill = MagicMock()
    return proc


async def test_start_creates_models_dir(tmp_path: Path, mock_process):
    """start() creates the models_dir if it doesn't exist."""
    from flopsy.llm_server import LLMServer

    models_dir = tmp_path / "gguf"
    s = LLMServer(models_dir=models_dir, binary_path="/usr/bin/llama-server")

    with (
        patch("asyncio.create_subprocess_exec", return_value=mock_process),
        patch.object(s, "_wait_for_healthy", new_callable=AsyncMock),
    ):
        await s.start()

    assert models_dir.is_dir()
    await s.stop()


async def test_start_spawns_subprocess_with_correct_flags(tmp_path: Path, mock_process):
    """start() passes all expected CLI flags to llama-server."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(
        models_dir=tmp_path,
        binary_path="/usr/bin/llama-server",
        host="127.0.0.1",
        port=18424,
        ctx_size=4096,
        gpu_layers=99,
    )

    with (
        patch("asyncio.create_subprocess_exec", return_value=mock_process) as mock_exec,
        patch.object(s, "_wait_for_healthy", new_callable=AsyncMock),
    ):
        await s.start()

    args = mock_exec.call_args
    cmd = args[0]  # positional args = the command + flags

    assert cmd[0] == "/usr/bin/llama-server"
    assert "--host" in cmd
    assert cmd[cmd.index("--host") + 1] == "127.0.0.1"
    assert "--port" in cmd
    assert cmd[cmd.index("--port") + 1] == "18424"
    assert "-c" in cmd
    assert cmd[cmd.index("-c") + 1] == "4096"
    assert "-ngl" in cmd
    assert cmd[cmd.index("-ngl") + 1] == "99"
    assert "--parallel" in cmd
    assert cmd[cmd.index("--parallel") + 1] == "1"
    assert "--api-key" in cmd
    assert cmd[cmd.index("--api-key") + 1] == s.api_key
    assert "--models-dir" in cmd
    assert cmd[cmd.index("--models-dir") + 1] == str(tmp_path)
    assert "--models-max" in cmd
    assert cmd[cmd.index("--models-max") + 1] == "1"
    assert "--no-models-autoload" in cmd

    await s.stop()


async def test_start_calls_wait_for_healthy(tmp_path: Path, mock_process):
    """start() waits for the server to become healthy."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")

    with (
        patch("asyncio.create_subprocess_exec", return_value=mock_process),
        patch.object(s, "_wait_for_healthy", new_callable=AsyncMock) as mock_wait,
    ):
        await s.start()

    mock_wait.assert_awaited_once()
    await s.stop()


async def test_start_without_binary_raises(tmp_path: Path):
    """start() raises LLMServerError when no binary is configured or found."""
    from flopsy.llm_server import LLMServer, LLMServerError

    s = LLMServer(models_dir=tmp_path, binary_path=None)

    with (
        patch("flopsy.llm_server.find_llama_server_binary", return_value=None),
        pytest.raises(LLMServerError, match="llama-server binary not found"),
    ):
        await s.start()


async def test_stop_terminates_process(tmp_path: Path, mock_process):
    """stop() terminates the subprocess."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")

    with (
        patch("asyncio.create_subprocess_exec", return_value=mock_process),
        patch.object(s, "_wait_for_healthy", new_callable=AsyncMock),
    ):
        await s.start()

    # Make wait() return quickly after terminate
    mock_process.wait = AsyncMock(return_value=0)
    await s.stop()

    mock_process.terminate.assert_called_once()
    assert s.is_running is False


async def test_stop_kills_if_terminate_times_out(tmp_path: Path, mock_process):
    """stop() calls kill() if terminate doesn't exit in time."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")

    with (
        patch("asyncio.create_subprocess_exec", return_value=mock_process),
        patch.object(s, "_wait_for_healthy", new_callable=AsyncMock),
    ):
        await s.start()

    # Simulate terminate not working — wait raises TimeoutError
    mock_process.wait = AsyncMock(side_effect=asyncio.TimeoutError)
    mock_process.returncode = None

    await s.stop()

    mock_process.terminate.assert_called_once()
    mock_process.kill.assert_called_once()


async def test_is_running_true_after_start(tmp_path: Path, mock_process):
    """is_running is True after successful start()."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")

    with (
        patch("asyncio.create_subprocess_exec", return_value=mock_process),
        patch.object(s, "_wait_for_healthy", new_callable=AsyncMock),
    ):
        await s.start()

    assert s.is_running is True
    await s.stop()


# ---------------------------------------------------------------------------
# LLMServer — HTTP API methods
# ---------------------------------------------------------------------------

async def test_check_health_returns_status(tmp_path: Path):
    """check_health() GETs /health and returns the status string."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")

    mock_resp = AsyncMock()
    mock_resp.status = 200
    mock_resp.json = AsyncMock(return_value={"status": "ok"})

    mock_session = AsyncMock()
    mock_session.get = MagicMock(return_value=_async_ctx(mock_resp))

    with patch("aiohttp.ClientSession", return_value=_async_ctx_session(mock_session)):
        result = await s.check_health()

    assert result == "ok"


async def test_load_model_posts_with_auth(tmp_path: Path):
    """load_model() POSTs to /models/load with Bearer auth and filename."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")

    mock_resp = AsyncMock()
    mock_resp.status = 200
    mock_resp.json = AsyncMock(return_value={"status": "ok"})
    mock_resp.raise_for_status = MagicMock()

    mock_session = AsyncMock()
    mock_session.post = MagicMock(return_value=_async_ctx(mock_resp))

    with patch("aiohttp.ClientSession", return_value=_async_ctx_session(mock_session)):
        await s.load_model("model.gguf")

    call_args = mock_session.post.call_args
    assert "/models/load" in call_args[0][0]
    headers = call_args[1].get("headers", {})
    assert headers["Authorization"] == f"Bearer {s.api_key}"
    assert s.loaded_model == "model.gguf"


async def test_unload_model_posts_with_auth(tmp_path: Path):
    """unload_model() POSTs to /models/unload with Bearer auth."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")
    s._loaded_model = "model.gguf"

    mock_resp = AsyncMock()
    mock_resp.status = 200
    mock_resp.json = AsyncMock(return_value={"status": "ok"})
    mock_resp.raise_for_status = MagicMock()

    mock_session = AsyncMock()
    mock_session.post = MagicMock(return_value=_async_ctx(mock_resp))

    with patch("aiohttp.ClientSession", return_value=_async_ctx_session(mock_session)):
        await s.unload_model()

    call_args = mock_session.post.call_args
    assert "/models/unload" in call_args[0][0]
    assert s.loaded_model is None


async def test_get_models_returns_list(tmp_path: Path):
    """get_models() GETs /models with auth and returns the response."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")

    models_data = [{"id": "model.gguf", "object": "model"}]
    mock_resp = AsyncMock()
    mock_resp.status = 200
    mock_resp.json = AsyncMock(return_value={"data": models_data})

    mock_session = AsyncMock()
    mock_session.get = MagicMock(return_value=_async_ctx(mock_resp))

    with patch("aiohttp.ClientSession", return_value=_async_ctx_session(mock_session)):
        result = await s.get_models()

    assert result == {"data": models_data}


# ---------------------------------------------------------------------------
# LLMServer — _wait_for_healthy
# ---------------------------------------------------------------------------

async def test_wait_for_healthy_polls_until_ok(tmp_path: Path):
    """_wait_for_healthy retries on failure then succeeds."""
    from flopsy.llm_server import LLMServer

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")
    # Fake a running process so _wait_for_healthy doesn't bail on dead process
    s._process = MagicMock()
    s._process.returncode = None

    call_count = 0

    async def mock_health():
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            raise ConnectionError("not ready")
        return "ok"

    with patch.object(s, "check_health", side_effect=mock_health):
        await s._wait_for_healthy(timeout=5, poll_interval=0.01)

    assert call_count == 3


async def test_wait_for_healthy_timeout_raises(tmp_path: Path):
    """_wait_for_healthy raises LLMServerError on timeout."""
    from flopsy.llm_server import LLMServer, LLMServerError

    s = LLMServer(models_dir=tmp_path, binary_path="/usr/bin/llama-server")
    s._process = MagicMock()
    s._process.returncode = None

    async def always_fail():
        raise ConnectionError("not ready")

    with (
        patch.object(s, "check_health", side_effect=always_fail),
        pytest.raises(LLMServerError, match="did not become healthy"),
    ):
        await s._wait_for_healthy(timeout=0.1, poll_interval=0.02)


# ---------------------------------------------------------------------------
# LLMServerError
# ---------------------------------------------------------------------------

def test_llm_server_error_is_exception():
    """LLMServerError is a standard Exception subclass."""
    from flopsy.llm_server import LLMServerError

    err = LLMServerError("test error")
    assert isinstance(err, Exception)
    assert str(err) == "test error"


# ---------------------------------------------------------------------------
# Helpers for mocking aiohttp context managers
# ---------------------------------------------------------------------------

class _async_ctx:
    """Wraps a mock to work as an async context manager (for response)."""

    def __init__(self, obj):
        self._obj = obj

    async def __aenter__(self):
        return self._obj

    async def __aexit__(self, *args):
        pass


class _async_ctx_session:
    """Wraps a mock session to work as both sync and async context manager."""

    def __init__(self, session):
        self._session = session
        # Proxy attribute access so mock_session.get / .post work
        self.get = session.get
        self.post = session.post

    def __enter__(self):
        return self._session

    def __exit__(self, *args):
        pass

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, *args):
        pass
