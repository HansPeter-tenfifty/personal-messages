#!/bin/bash
launcher="$HOME/Library/Application Support/WhatsApp Bridge/mcp"
if [[ ! -x "$launcher" ]]; then
    echo 'Open Start WhatsApp.command from the WhatsApp Bridge folder to set up the bridge first.' >&2
    exit 1
fi
exec "$launcher"
