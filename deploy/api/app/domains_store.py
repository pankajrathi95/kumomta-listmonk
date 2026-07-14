from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import Settings


def _runtime_paths() -> List[Path]:
    policy = os.getenv("POLICY_DIR", "/data/policy")
    candidates = [
        os.getenv("DOMAINS_RUNTIME_PATH", ""),
        f"{policy}/domains.runtime.json",
        f"{policy}/domains.json",
        "/domains/domains.runtime.json",
        "/opt/kumomta/etc/policy/domains.runtime.json",
        str(Path(__file__).resolve().parents[2] / "policy" / "domains.runtime.json"),
        str(Path(__file__).resolve().parents[2] / "policy" / "domains.json"),
    ]
    return [Path(p) for p in candidates if p]


def load_registry() -> Dict[str, Any]:
    for path in _runtime_paths():
        if path.is_file():
            try:
                data = json.loads(path.read_text())
                # runtime vs registry shapes both have domains[]
                if "domains" in data:
                    return data
            except Exception:
                continue
    return {"version": 1, "public_ip": "", "helo_hostname": "", "domains": []}


def list_domain_names(settings: Settings) -> List[str]:
    reg = load_registry()
    names = [d.get("name", "").lower() for d in reg.get("domains", []) if d.get("name")]
    if names:
        return sorted(set(names))
    return sorted(settings.domain_set - {"*"})


def get_domain_entry(name: str) -> Optional[Dict[str, Any]]:
    name = name.lower()
    for d in load_registry().get("domains", []):
        if d.get("name", "").lower() == name:
            return d
    return None


def is_domain_allowed(from_email_domain: str, settings: Settings) -> bool:
    d = from_email_domain.lower()
    if "*" in settings.domain_set:
        return True
    names = set(list_domain_names(settings))
    names |= settings.domain_set
    return d in names


def public_ip(settings: Settings) -> str:
    reg = load_registry()
    return reg.get("public_ip") or os.getenv("PUBLIC_IP", "") or "YOUR_PUBLIC_IP"


def helo_hostname(settings: Settings) -> str:
    reg = load_registry()
    return reg.get("helo_hostname") or os.getenv("KUMO_HELO_HOSTNAME", "") or "mail.localhost"
