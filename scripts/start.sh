#!/bin/sh
set -eu

# Run Alembic migrations against DIRECT_DATABASE_URL (Neon direct) when set,
# otherwise fall back to DATABASE_URL.
MIGRATE_URL="${DIRECT_DATABASE_URL:-${DATABASE_URL:-}}"
if [ -n "$MIGRATE_URL" ]; then
    echo "Running database migrations..."
    DATABASE_URL="$MIGRATE_URL" alembic upgrade head
fi

# Fetch and safely extract dataset at runtime if not already present (data/ is not committed).
DATA_PATH="${DATA_DIR:-data/twiggy_genie_v1}"
if [ ! -f "$DATA_PATH/restaurants.json" ] || [ ! -f "$DATA_PATH/dishes.json" ]; then
    echo "Dataset missing at $DATA_PATH; downloading safely..."
    python -m scripts.fetch_data --dest "$(dirname "$DATA_PATH")"
fi

# Idempotent seed preserving exact dataset IDs (R001-R120, D0001-D3000).
echo "Seeding catalog (idempotent)..."
python -m scripts.seed --data-dir "$DATA_PATH"

echo "Starting Twiggy + Genie on 0.0.0.0:${PORT:-8000} (1 worker)..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
