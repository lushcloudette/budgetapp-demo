#!/bin/bash
export PATH="/Users/ouoyy/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
export HOME="/Users/ouoyy"
export PYTHONPATH="/Users/ouoyy/Library/Python/3.9/lib/python/site-packages"
export PYTHONNOUSERSITE=0

cd /Users/ouoyy/budgetapp
exec /Library/Developer/CommandLineTools/usr/bin/python3 \
    -m uvicorn budget_server:app \
    --host 0.0.0.0 --port 8766 \
    --loop asyncio --http h11 \
    --log-level error
