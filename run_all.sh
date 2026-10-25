#!/bin/bash
cd "$(dirname "$0")"

echo "Running Stage 1: Scrape"
python3 scrape.py || echo "Stage 1 failed"

echo "Running Stage 2: HTTP Check"
bash check.sh || echo "Stage 2 failed"

echo "Running Stage 2b: Recheck"
python3 recheck.py || echo "Stage 2b failed"

echo "Running Stage 3: Classify"
python3 classify.py || echo "Stage 3 failed"

echo "Running Stage 4: Render Tier 1"
python3 render_check.py || echo "Stage 4 failed"

echo "Running Stage 5: Render Tier 2 (Flagged)"
python3 render_flagged.py || echo "Stage 5 failed"

echo "Running Stage 6: Merge & Report"
python3 merge_report.py || echo "Stage 6 failed"

echo "Pipeline complete."
