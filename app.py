"""GTB Steel Asset Management — entry point.

Development:   python app.py
Production:    waitress-serve --host 0.0.0.0 --port 5000 app:app
"""
from __future__ import annotations

import sys

from gtb import create_app
from gtb.config import HOST, PORT

app = create_app()


def main() -> None:
    banner = (
        "\n"
        "  GTB STEEL · ASSET MANAGEMENT\n"
        f"  Listening on http://127.0.0.1:{PORT}\n"
        f"  Network access: http://<this-server-ip>:{PORT}\n"
        "  Press Ctrl+C to stop.\n"
    )
    print(banner, flush=True)
    try:
        from waitress import serve
    except ImportError:
        print("Waitress is not installed — using the Flask development server.")
        app.run(host=HOST, port=PORT, debug=False, use_reloader=False)
    else:
        serve(app, host=HOST, port=PORT, threads=4)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
        sys.exit(0)
