#!/bin/bash
launcher="$HOME/Library/Application Support/WhatsApp Bridge/mcp"
if [[ ! -x "$launcher" ]]; then
    echo 'Run personal-messages start in Terminal to set up Personal Messages.' >&2
    exit 1
fi
exec "$launcher"
