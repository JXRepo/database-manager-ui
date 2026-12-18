#!/usr/bin/env bash
set -euo pipefail

python -m pip install -r requirements.txt
python manage.py prepare_assistant_model
python manage.py collectstatic --clear --no-input
python manage.py migrate --noinput
python manage.py backfill_collection_summaries --all
python manage.py backfill_graph_facets --all
python manage.py backfill_chart_summaries --all
