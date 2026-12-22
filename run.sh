#!/bin/bash
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q -r app/requirements.txt; }
(sleep 4; open http://127.0.0.1:8000) &
.venv/bin/python app/server.py
