"""`python -m poeci` starts the local server on http://127.0.0.1:8765"""
import os

import uvicorn


def main() -> None:
    from .api.app import create_app

    host = os.environ.get("POECI_HOST", "127.0.0.1")  # local only by default
    port = int(os.environ.get("POECI_PORT", "8765"))
    print("Loading game data, the page opens by itself in a moment...", flush=True)
    app = create_app(overlay=True, auto_update=True)
    print(f"PoE1 Crafting Intelligence running at http://{host}:{port}  (keep this window open; Ctrl+C to stop)", flush=True)
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
