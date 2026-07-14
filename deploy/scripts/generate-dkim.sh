#!/usr/bin/env bash
# Back-compat wrapper → add-domain.sh (multi-domain registry)
exec "$(cd "$(dirname "$0")" && pwd)/add-domain.sh" "$@"
