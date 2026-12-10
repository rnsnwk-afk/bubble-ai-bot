#!/usr/bin/env bash
# Chat-only bot: no Mini App, no tunnel.
cd "$(dirname "$0")"
exec python3 -m bot.main
