"""Production entry point for the Satisar Archives Flask app.

    pip install -r requirements.txt
    python serve.py

Everything comes from the environment (see PRODUCTION.md), so the same command
works locally and on a host:

    HOST             default 127.0.0.1   (set 0.0.0.0 inside a container/VPS)
    PORT             default 5000        (some hosts inject this automatically)
    WEB_CONCURRENCY  default 4           (worker threads in this one process)

This runs the WSGI object from app.py through waitress. The Flask development
server in app.py is for local work only and must not be publicly reachable.
"""

import os

from waitress import serve

from app import app

if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    threads = int(os.environ.get("WEB_CONCURRENCY", "4"))
    print(f"Satisar Archives serving on http://{host}:{port} ({threads} threads)")
    serve(app, host=host, port=port, threads=threads)
