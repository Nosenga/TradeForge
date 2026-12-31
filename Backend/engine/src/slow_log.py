"""Writes every request that takes longer than a second to the log, so a slow page can be traced: how long, and which
address. Nothing after the question mark, no names, no tokens."""
import asyncio
import faulthandler
import sys
import time

SLOW = 1.0
FROZEN = 8                 # seconds without any sign of life


class SlowLog:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        began = time.perf_counter()
        try:
            await self.app(scope, receive, send)
        finally:
            took = time.perf_counter() - began
            if took >= SLOW:
                print(f"🐢 {took:.1f}s {scope['method']} {scope['path']}", flush=True)


async def watch_freezes():
    """If the whole backend stands still, write where every part of it is waiting (file and line only). Python itself can't
    do that while it is stuck, so this uses the timer that faulthandler runs outside it. Each pass resets the timer."""
    try:
        while True:
            faulthandler.dump_traceback_later(FROZEN, file=sys.__stderr__)
            await asyncio.sleep(2)
    except (AttributeError, ValueError, OSError):          # no real output to write to, as in some tests
        pass
    finally:
        faulthandler.cancel_dump_traceback_later()
