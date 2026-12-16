#!/bin/zsh
cd "$(dirname "$0")"
.venv/bin/python -m backend.app.cloudbet_check
