"""In-process and Redis Pub/Sub cancellation for streaming chat responses."""

from __future__ import annotations

import asyncio
import uuid

CANCEL_CHANNEL_PREFIX = "chat:cancel:"

# Local task map paired with Redis Pub/Sub so cancellation works across replicas.
active_streams: dict[uuid.UUID, asyncio.Task] = {}


def cancel_stream(conversation_id: uuid.UUID) -> bool:
    """Cancel an in-flight stream in this process; False if none is active."""
    task = active_streams.get(conversation_id)
    if task is None or task.done():
        return False
    task.cancel()
    return True


async def publish_cancel_stream(stream_id: uuid.UUID, redis_client=None) -> bool:
    """Publish a cancellation signal on Redis ``chat:cancel:<stream_id>``."""
    local_cancelled = cancel_stream(stream_id)
    redis = redis_client
    if redis is None:
        try:
            from core.redis import get_redis_client

            redis = get_redis_client()
        except Exception:
            redis = None
    if redis is not None:
        try:
            receivers = await redis.publish(
                f"{CANCEL_CHANNEL_PREFIX}{stream_id}", "cancel"
            )
            return local_cancelled or bool(receivers)
        except Exception:
            pass
    return local_cancelled


async def watch_redis_cancel(
    stream_id: uuid.UUID, task: asyncio.Task, redis_client
) -> None:
    """Subscribe to ``chat:cancel:<stream_id>`` and cancel the local stream task."""
    channel = f"{CANCEL_CHANNEL_PREFIX}{stream_id}"
    pubsub = redis_client.pubsub()
    try:
        await pubsub.subscribe(channel)
        async for message in pubsub.listen():
            if message and message.get("type") == "message":
                if not task.done():
                    task.cancel()
                break
    except asyncio.CancelledError:
        return
    except Exception:
        return
    finally:
        try:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
        except Exception:
            pass
