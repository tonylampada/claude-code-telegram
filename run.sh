#!/bin/bash
cd "$(dirname "$0")"
unset CLAUDECODE

# Under systemd, shells are non-interactive so .bashrc early-exits.
# Source .profile to get ~/.local/bin and other PATH entries so the
# Claude Code subprocess sees the same tools as a terminal.
source ~/.profile 2>/dev/null

source .venv/bin/activate
python -m src.main
