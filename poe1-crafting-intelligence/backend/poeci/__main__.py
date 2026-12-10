"""`python -m poeci` starts the local server on http://127.0.0.1:8765

It runs without a window (see scripts/start.ps1) and stops by itself a few minutes after the app window was closed."""
import os
import threading
import time

import uvicorn

IDLE_S = float(os.environ.get("POECI_IDLE_S", 300))  # an open app window asks for its status every minute, even minimised


def stop_when_unused(server: uvicorn.Server, seen: list[float], idle_s: float = IDLE_S, tick_s: float = 10) -> None:
    last_tick = time.monotonic()
    while not server.should_exit:
        time.sleep(tick_s)
        now = time.monotonic()
        if now - last_tick > 3 * tick_s:  # the PC slept: give the window time to wake up too
            seen[0] = now
        last_tick = now
        if now - seen[0] > idle_s:
            server.should_exit = True


def main() -> None:
    from .api.app import create_app

    host = os.environ.get("POECI_HOST", "127.0.0.1")  # local only by default
    port = int(os.environ.get("POECI_PORT", "8765"))
    print("Loading game data, the page opens by itself in a moment...", flush=True)
    app = create_app(overlay=True, auto_update=True)
    seen = [time.monotonic()]

    @app.middleware("http")
    async def note_use(request, call_next):
        if "Mozilla" in request.headers.get("user-agent", ""):  # the app window; the overlay alone does not keep the server running
            seen[0] = time.monotonic()
        return await call_next(request)

    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
    threading.Thread(target=stop_when_unused, args=(server, seen), daemon=True).start()
    print(f"PoE1 Crafting Intelligence running at http://{host}:{port}  (stops by itself when the app window has been closed for 5 minutes)", flush=True)
    try:
        server.run()
    finally:
        if app.state.st.overlay and app.state.st.overlay.poll() is None:
            app.state.st.overlay.terminate()  # useless without the server


if __name__ == "__main__":
    main()
