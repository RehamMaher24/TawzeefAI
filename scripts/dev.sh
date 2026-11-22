#!/usr/bin/env bash
set -euo pipefail

if [[ ! -f .env ]]; then
  echo "Missing .env. Copy .env.example to .env and replace all CHANGE-ME values first." >&2
  exit 1
fi

case "${1:-up}" in
  up)
    docker compose --env-file .env up --build
    ;;
  down)
    docker compose --env-file .env down
    ;;
  logs)
    docker compose --env-file .env logs -f "${2:-}"
    ;;
  *)
    echo "Usage: $0 [up|down|logs [service]]" >&2
    exit 2
    ;;
esac
