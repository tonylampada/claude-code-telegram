#!/bin/bash
cd "$(dirname "$0")"
systemctl --user daemon-reload
systemctl --user enable --now claude-telegram-bot
systemctl --user restart claude-telegram-bot
systemctl --user status claude-telegram-bot
