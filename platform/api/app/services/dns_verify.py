from __future__ import annotations
import dns.resolver
from typing import Any


def _txt(name: str) -> list[str]:
    try:
        answers = dns.resolver.resolve(name, "TXT")
        out = []
        for r in answers:
            # join TXT chunks
            out.append("".join(p.decode() if isinstance(p, bytes) else p for p in r.strings))
        return out
    except Exception:
        return []


def verify_domain_dns(
    domain: str,
    *,
    public_ip: str,
    selector: str,
    dkim_public: str,
) -> dict[str, Any]:
    detail: dict[str, Any] = {"spf": {}, "dkim": {}, "dmarc": {}}
    # SPF
    spf_records = _txt(domain)
    spf_ok = False
    for rec in spf_records:
        if rec.startswith("v=spf1") and (not public_ip or f"ip4:{public_ip}" in rec or "include:" in rec):
            # require ip4 match if we know public_ip
            if public_ip:
                spf_ok = f"ip4:{public_ip}" in rec
            else:
                spf_ok = True
            detail["spf"] = {"records": spf_records, "matched": rec}
            break
    if not detail["spf"]:
        detail["spf"] = {"records": spf_records, "matched": None}

    # DKIM
    dkim_name = f"{selector}._domainkey.{domain}"
    dkim_records = _txt(dkim_name)
    dkim_ok = False
    for rec in dkim_records:
        if "v=DKIM1" in rec and dkim_public and dkim_public[:40] in rec.replace(" ", ""):
            dkim_ok = True
            detail["dkim"] = {"name": dkim_name, "records": dkim_records, "matched": True}
            break
        if "v=DKIM1" in rec and "p=" in rec:
            # partial: record exists
            detail["dkim"] = {"name": dkim_name, "records": dkim_records, "matched": "present"}
            # still require public key fragment if we have one
            if dkim_public and dkim_public[:20] in rec.replace(" ", ""):
                dkim_ok = True
    if "dkim" not in detail or not detail["dkim"]:
        detail["dkim"] = {"name": dkim_name, "records": dkim_records, "matched": False}

    # DMARC
    dmarc_records = _txt(f"_dmarc.{domain}")
    dmarc_ok = any(r.startswith("v=DMARC1") for r in dmarc_records)
    detail["dmarc"] = {"records": dmarc_records, "ok": dmarc_ok}

    verified = spf_ok and dkim_ok and dmarc_ok
    return {
        "spf_ok": spf_ok,
        "dkim_ok": dkim_ok,
        "dmarc_ok": dmarc_ok,
        "verified": verified,
        "detail": detail,
    }
