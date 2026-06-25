"""Entrypoint to serve the Transcontract translator HTTP API."""

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "translator_app.api:app",
        host=os.environ.get("API_HOST", "127.0.0.1"),
        port=int(os.environ.get("API_PORT", "8000")),
        reload=bool(os.environ.get("API_RELOAD")),
    )
