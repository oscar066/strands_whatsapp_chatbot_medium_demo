#!/bin/bash

# Webhook URL
WEBHOOK_URL="https://<YOUR_API_GATEWAY_ID>.execute-api.<REGION>.amazonaws.com/Prod/webhook"

# Default query if none provided
QUERY=${1:-"Hello"}

# Random message ID
MESSAGE_ID="test-$(date +%s)"

echo "Testing query: $QUERY"
echo "Sending to: $WEBHOOK_URL"

curl -X POST "$WEBHOOK_URL" \
     -H "Content-Type: application/json" \
     -d '{
          "event": "messages.upsert",
          "data": {
            "key": {
              "remoteJid": "254700000000@s.whatsapp.net",
              "fromMe": false,
              "id": "'"$MESSAGE_ID"'"
            },
            "message": {
              "conversation": "'"$QUERY"'"
            }
          }
        }'

echo -e "\n\nRequest sent."
