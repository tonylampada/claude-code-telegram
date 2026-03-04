#!/bin/bash
cd "$(dirname "$0")"
unset CLAUDECODE
source .venv/bin/activate
python -m src.main
