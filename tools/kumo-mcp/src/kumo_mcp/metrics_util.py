"""Helpers for filtering and summarizing Prometheus /metrics and metrics.json."""

from __future__ import annotations

import re
from typing import Any, Optional


def filter_metrics_text(
    text: str,
    *,
    name_regex: Optional[str] = None,
    name_prefix: Optional[str] = None,
    names: Optional[list[str]] = None,
    max_lines: int = 5000,
) -> str:
    """Filter Prometheus text exposition format by metric family name."""
    name_set = set(names or [])
    compiled = re.compile(name_regex) if name_regex else None

    def keep_family(fname: str) -> bool:
        if name_set and fname not in name_set:
            return False
        if name_prefix and not fname.startswith(name_prefix):
            return False
        if compiled and not compiled.search(fname):
            return False
        return bool(name_set or name_prefix or compiled) or True

    # If no filters, still apply max_lines
    any_filter = bool(name_set or name_prefix or compiled)

    out: list[str] = []
    current_name: Optional[str] = None
    include = not any_filter

    for line in text.splitlines():
        if line.startswith("# HELP ") or line.startswith("# TYPE "):
            parts = line.split(" ", 3)
            if len(parts) >= 3:
                current_name = parts[2]
                include = keep_family(current_name) if any_filter else True
        elif line and not line.startswith("#"):
            # sample line: metric_name{labels} value  or metric_name value
            m = re.match(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)", line)
            if m:
                current_name = m.group(1)
                # strip _bucket/_sum/_count for histogram filters? keep exact
                base = current_name
                for suffix in ("_bucket", "_sum", "_count", "_created"):
                    if base.endswith(suffix):
                        # still allow matching on full or base family via prefix/regex
                        break
                include = keep_family(current_name) if any_filter else True
                # also try matching family without suffixes for name_set
                if any_filter and not include and name_set:
                    for suffix in ("_bucket", "_sum", "_count", "_created"):
                        if current_name.endswith(suffix):
                            fam = current_name[: -len(suffix)]
                            if fam in name_set:
                                include = True
                            break

        if include:
            out.append(line)
            if len(out) >= max_lines:
                out.append(f"# ... truncated at {max_lines} lines")
                break

    return "\n".join(out)


def filter_metrics_json(
    data: Any,
    *,
    name_regex: Optional[str] = None,
    name_prefix: Optional[str] = None,
    names: Optional[list[str]] = None,
) -> Any:
    """Filter metrics.json object (top-level metric name keys)."""
    if not isinstance(data, dict):
        return data

    name_set = set(names or [])
    compiled = re.compile(name_regex) if name_regex else None
    any_filter = bool(name_set or name_prefix or compiled)
    if not any_filter:
        return data

    result = {}
    for key, value in data.items():
        if name_set and key not in name_set:
            continue
        if name_prefix and not key.startswith(name_prefix):
            continue
        if compiled and not compiled.search(key):
            continue
        result[key] = value
    return result


def summarize_delivery_counters(metrics_json: dict[str, Any]) -> dict[str, Any]:
    """Extract high-signal delivery counters from metrics.json."""

    def gauge_or_counter(name: str) -> Any:
        entry = metrics_json.get(name)
        if entry is None:
            return None
        if isinstance(entry, dict) and "value" in entry:
            return entry["value"]
        return entry

    keys = [
        "total_messages_received",
        "total_messages_delivered",
        "total_messages_fail",
        "total_messages_transfail",
        "message_count",
        "ready_count",
        "scheduled_count",
        "scheduled_count_total",
        "scheduled_queue_count",
        "connection_count",
        "memory_usage",
        "memory_limit",
        "disk_free_percent",
    ]
    summary = {k: gauge_or_counter(k) for k in keys if k in metrics_json}

    # labeled rollups if present
    for name in (
        "total_messages_delivered_by_provider",
        "total_messages_fail_by_provider",
        "total_messages_transfail_by_provider",
        "queued_count_by_provider",
        "connection_count_by_provider",
        "scheduled_by_domain",
        "scheduled_by_tenant",
    ):
        if name in metrics_json:
            summary[name] = metrics_json[name]

    return summary
