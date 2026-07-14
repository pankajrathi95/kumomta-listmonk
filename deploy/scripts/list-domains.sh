#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REG="$ROOT/policy/domains.json"
python3 - "$REG" <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
if not p.exists():
    print("No domains registry yet. Add one: ./scripts/add-domain.sh example.com")
    sys.exit(0)
reg = json.loads(p.read_text())
print(f"Public IP:     {reg.get('public_ip') or '(not set)'}")
print(f"HELO / PTR:    {reg.get('helo_hostname') or '(not set)'}")
print(f"Domains ({len(reg.get('domains', []))}):")
for d in reg.get("domains", []):
    print(f"  - {d.get('name')}  status={d.get('status')}  selector={d.get('selector')}  created={d.get('created_at')}")
if not reg.get("domains"):
    print("  (none)  →  ./scripts/add-domain.sh yourdomain.com")
PY
