"""Run the API natively on Windows with a psycopg-compatible event loop."""

import asyncio
import os

if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
    # psycopg async cannot run on Windows' default ProactorEventLoop.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.environ.get("API_PORT", "8000")),
        # uvicorn's Windows default is ProactorEventLoop, which psycopg async
        # cannot use. "none" lets our Selector policy above take effect.
        loop="none",
        log_level="info",
    )
