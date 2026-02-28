#!/bin/bash
cd "$(dirname "$0")"
systemctl --user daemon-reload
systemctl --user enable --now claude-telegram-bot
systemctl --user restart claude-telegram-bot
# Note: when run from inside a Claude Code session, the script may exit with
# code 144 because restarting the bot kills the parent process. This is normal
# - the bot restarts successfully regardless.
