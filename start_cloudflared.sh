#!/bin/bash
URL_FILE="/Users/ouoyy/budgetapp/cloudflared_url.txt"
LOG="/Users/ouoyy/budgetapp/logs/cloudflared.log"

echo "" > "$URL_FILE"

/opt/homebrew/bin/cloudflared tunnel --url http://localhost:8766 2>&1 | tee "$LOG" | while IFS= read -r line; do
    if echo "$line" | grep -q "trycloudflare.com"; then
        url=$(echo "$line" | grep -o 'https://[^ ]*trycloudflare\.com')
        if [ -n "$url" ]; then
            echo "$url" > "$URL_FILE"
            echo "[$(date '+%H:%M')] Tunnel URL: $url"
        fi
    fi
done
