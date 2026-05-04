"""WebSocket routes for generation, queue updates, logs, and chat streaming."""

from __future__ import annotations

import asyncio
import json
import logging

import aiohttp
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from flopsy.api.queue_routes import validate_job_params
from flopsy.api.schemas import validation_detail
from flopsy.app_services import AppServices
from flopsy.job_queue import JobType, QueueManager
from flopsy.llm_server import LLMServer
from flopsy.log_stream import get_backfill, register_client, unregister_client

logger = logging.getLogger("flopsy")
router = APIRouter()


def _services(websocket: WebSocket) -> AppServices | None:
    return getattr(websocket.app.state, "services", None)


def _queue_mgr(websocket: WebSocket) -> QueueManager | None:
    services = _services(websocket)
    return services.queue_mgr if services else None


@router.websocket("/ws/generate")
async def ws_generate_legacy(websocket: WebSocket):
    """Legacy WebSocket generation endpoint.

    Internally submits a job to the queue and bridges the queue's
    broadcast events back to the legacy per-connection protocol.
    """
    await websocket.accept()

    try:
        data = await websocket.receive_json()
        if data.get("type") != "generate":
            await websocket.close(code=1008, reason="Expected generate request")
            return

        params = {k: v for k, v in data.items() if k != "type"}
        try:
            params = validate_job_params(JobType.GENERATE, params)
        except (ValidationError, ValueError) as e:
            message = validation_detail(e) if isinstance(e, ValidationError) else str(e)
            await websocket.send_json({"type": "error", "message": message})
            return
        except Exception as e:
            await websocket.send_json({"type": "error", "message": str(e)})
            return

        queue_mgr = _queue_mgr(websocket)
        if queue_mgr is None:
            await websocket.send_json({"type": "error", "message": "Queue manager is not initialized"})
            return

        try:
            job = await queue_mgr.submit(JobType.GENERATE, params)
        except Exception as e:
            await websocket.send_json({"type": "error", "message": str(e)})
            return

        async def listener():
            try:
                while True:
                    msg = await websocket.receive_json()
                    if msg.get("type") == "cancel":
                        await queue_mgr.cancel(job.id)
                        break
            except (WebSocketDisconnect, Exception):
                await queue_mgr.cancel(job.id)

        listener_task = asyncio.create_task(listener())

        client_queue: asyncio.Queue = asyncio.Queue(maxsize=100)
        queue_mgr.register_ws_client(client_queue)

        try:
            while True:
                msg = await client_queue.get()
                if msg is None:
                    break

                if msg["job"]["id"] != job.id:
                    continue

                event = msg["event"]
                job_data = msg["job"]

                if event == "started":
                    await websocket.send_json({"type": "generating"})
                elif event == "step":
                    step_msg = {
                        "type": "step",
                        "step": job_data["current_step"],
                        "total_steps": job_data["total_steps"],
                    }
                    if job_data.get("preview_b64"):
                        step_msg["preview"] = job_data["preview_b64"]
                    await websocket.send_json(step_msg)
                elif event == "completed":
                    result = job_data.get("result", {})
                    await websocket.send_json({
                        "type": "complete",
                        **result,
                    })
                    break
                elif event in ("failed", "cancelled"):
                    await websocket.send_json({
                        "type": "error" if event == "failed" else "cancelled",
                        "message": job_data.get("error", ""),
                    })
                    break
        finally:
            queue_mgr.unregister_ws_client(client_queue)
            listener_task.cancel()

    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error("WebSocket error: %s", e, exc_info=True)
    finally:
        try:
            await websocket.close()
        except Exception:
            pass


@router.websocket("/ws/queue")
async def queue_ws(websocket: WebSocket):
    """Persistent WebSocket for job queue status updates."""
    await websocket.accept()

    queue_mgr = _queue_mgr(websocket)
    if queue_mgr is None:
        await websocket.send_json({"event": "error", "message": "Queue manager is not initialized"})
        await websocket.close()
        return

    client_queue: asyncio.Queue = asyncio.Queue(maxsize=100)
    queue_mgr.register_ws_client(client_queue)

    async def sender():
        try:
            while True:
                msg = await client_queue.get()
                if msg is None:
                    break
                await websocket.send_json(msg)
        except Exception:
            pass

    async def receiver():
        try:
            while True:
                data = await websocket.receive_json()
                msg_type = data.get("type")
                if msg_type == "cancel" and "job_id" in data:
                    await queue_mgr.cancel(data["job_id"])
                elif msg_type == "get_queue":
                    snapshot = queue_mgr.get_queue_snapshot()
                    await websocket.send_json({
                        "event": "queue_snapshot",
                        "jobs": snapshot,
                    })
        except Exception:
            pass

    sender_task = asyncio.create_task(sender())
    receiver_task = asyncio.create_task(receiver())

    try:
        snapshot = queue_mgr.get_queue_snapshot()
        await websocket.send_json({
            "event": "queue_snapshot",
            "jobs": snapshot,
        })

        _done, pending = await asyncio.wait(
            [sender_task, receiver_task],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
    finally:
        queue_mgr.unregister_ws_client(client_queue)
        try:
            client_queue.put_nowait(None)
        except asyncio.QueueFull:
            pass


@router.websocket("/ws/logs")
async def logs_ws(websocket: WebSocket):
    """Read-only WebSocket streaming backend log messages."""
    await websocket.accept()

    client_queue = register_client()

    try:
        await websocket.send_json({"event": "backfill", "lines": get_backfill()})

        while True:
            line = await client_queue.get()
            if line is None:
                break
            await websocket.send_json({"event": "log", "line": line})
    except Exception:
        pass
    finally:
        unregister_client(client_queue)


@router.websocket("/ws/chat")
async def chat_ws(websocket: WebSocket):
    """Streaming chat via WebSocket. Proxies to llama-server SSE."""
    await websocket.accept()

    llm: LLMServer | None = getattr(websocket.app.state, "llm_server", None)
    if not llm or not llm.is_running:
        await websocket.send_json({"event": "error", "message": "Chat server not running"})
        await websocket.close()
        return

    try:
        while True:
            try:
                data = await websocket.receive_json()
            except Exception:
                break

            if data.get("event") == "cancel":
                continue

            messages = data.get("messages", [])
            if not messages:
                await websocket.send_json({"event": "error", "message": "No messages provided"})
                continue

            cancel_event = asyncio.Event()

            async def watch_cancel():
                try:
                    while True:
                        msg = await websocket.receive_json()
                        if msg.get("event") == "cancel":
                            cancel_event.set()
                            return
                except Exception:
                    cancel_event.set()

            cancel_task = asyncio.create_task(watch_cancel())

            payload = {
                "messages": messages,
                "stream": True,
            }
            if "temperature" in data:
                payload["temperature"] = data["temperature"]
            if "max_tokens" in data:
                payload["max_tokens"] = data["max_tokens"]
            if llm.loaded_model:
                payload["model"] = llm.loaded_model.removesuffix(".gguf")

            try:
                session = llm.get_session()
                async with session.post(
                    f"{llm.base_url}/v1/chat/completions",
                    json=payload,
                    headers=llm.auth_headers(),
                ) as resp:
                    if resp.status == 503:
                        await websocket.send_json({"event": "error", "message": "Model not loaded"})
                        continue
                    if resp.status != 200:
                        await websocket.send_json({"event": "error", "message": f"llama-server error: {resp.status}"})
                        continue

                    async for line_bytes in resp.content:
                        if cancel_event.is_set():
                            break
                        line = line_bytes.decode("utf-8", errors="replace").strip()
                        if not line.startswith("data: "):
                            continue
                        data_str = line[6:]
                        if data_str == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data_str)
                        except json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices", [])
                        if not choices:
                            continue
                        choice = choices[0]
                        delta = choice.get("delta", {})
                        content = delta.get("content")
                        finish_reason = choice.get("finish_reason")
                        if content:
                            await websocket.send_json({"event": "token", "content": content})
                        if finish_reason:
                            usage = chunk.get("usage", {})
                            timings = chunk.get("timings", {})
                            tps = timings.get("predicted_per_second", 0)
                            await websocket.send_json({
                                "event": "done",
                                "usage": {
                                    "prompt_tokens": usage.get("prompt_tokens", 0),
                                    "completion_tokens": usage.get("completion_tokens", 0),
                                },
                                "timings": {"tokens_per_second": round(tps, 1)},
                            })
                            break

            except aiohttp.ClientError as e:
                await websocket.send_json({"event": "error", "message": f"Connection error: {e}"})

            finally:
                cancel_task.cancel()

            if cancel_event.is_set():
                await websocket.send_json({"event": "done", "usage": {}, "timings": {"tokens_per_second": 0}})

    except Exception:
        pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
