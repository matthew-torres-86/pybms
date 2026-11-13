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

# Convert LOG_LEVEL to lowercase for uvicorn
LOG_LEVEL_LOWER=$(echo "${LOG_LEVEL:-info}" | tr '[:upper:]' '[:lower:]')

# Run uvicorn via poetry with auto-reload and debug mode
poetry run uvicorn app.main:app \
    --host 0.0.0.0 \
    --port "${APP_PORT:-8000}" \
    --reload \
    --log-level "$LOG_LEVEL_LOWER" \
    "$@"
