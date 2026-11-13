#!/bin/bash
# Development server launcher with auto-reload

set -e

# Load environment
if [ -f "env/dev.env" ]; then
    export $(cat env/dev.env | grep -v '^#' | xargs)
fi

echo "Starting dart-bms development server on port $APP_PORT..."
echo "Environment: $ENVIRONMENT"
echo "Log level: $LOG_LEVEL"
echo ""

# Run uvicorn with auto-reload and debug mode
uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${APP_PORT:-8000}" \
    --reload \
    --log-level "${LOG_LEVEL:-info}" \
    "$@"
