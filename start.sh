#!/usr/bin/env sh
# Starts the ChatSpectre API, worker and dashboard in this terminal. Ctrl+C stops all three.
cd "$(dirname "$0")/backend" && exec uv run python -m chatspectre.launcher "$@"
