#!/bin/bash
# Lambda entrypoint: the Lambda Web Adapter layer forwards requests to this server.
exec python -m uvicorn backend.main.server:app --host 127.0.0.1 --port "${AWS_LWA_PORT:-8000}" --log-level warning
