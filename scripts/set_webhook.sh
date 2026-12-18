#!/usr/bin/env bash
# Register the Telegram webhook. setWebhook replaces the whole configuration, so the
# URL, the secret, and allowed_updates must always be sent together: leaving one out
# resets it (no secret, or the default update types).
#
# TELEGRAM_WEBHOOK_SECRET in .env must equal the value set on Render, or every update
# is refused with a 401.
#
# Usage: scripts/set_webhook.sh https://<host>/telegram/webhook
set -euo pipefail

url="${1:?usage: scripts/set_webhook.sh <webhook-url>}"

# .env is read line by line, not sourced: values may be unquoted and contain spaces.
get() { grep "^$1=" .env | head -1 | cut -d= -f2-; }
token="$(get TELEGRAM_BOT_TOKEN)"
secret="$(get TELEGRAM_WEBHOOK_SECRET)"
if [ -z "$token" ] || [ -z "$secret" ]; then
  echo "TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET must be set in .env" >&2
  exit 1
fi

# callback_query is the Confirm/Cancel button taps; edited_message is left out on
# purpose (DECISIONS 009 ignores edits).
curl -fsS "https://api.telegram.org/bot${token}/setWebhook" \
  -d url="$url" \
  -d secret_token="$secret" \
  -d 'allowed_updates=["message","callback_query"]'
echo
