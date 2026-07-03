from kumo_mcp.metrics_util import (
    filter_metrics_json,
    filter_metrics_text,
    summarize_delivery_counters,
)

SAMPLE = """# HELP ready_count number of messages in ready queues
# TYPE ready_count gauge
ready_count{service="foo"} 3
# HELP total_messages_delivered delivered
# TYPE total_messages_delivered counter
total_messages_delivered 100
# HELP memory_usage bytes
# TYPE memory_usage gauge
memory_usage 12345
"""


def test_filter_metrics_text_prefix():
    out = filter_metrics_text(SAMPLE, name_prefix="total_")
    assert "total_messages_delivered" in out
    assert "memory_usage" not in out


def test_filter_metrics_text_names():
    out = filter_metrics_text(SAMPLE, names=["ready_count"])
    assert "ready_count" in out
    assert "memory_usage" not in out


def test_filter_metrics_json():
    data = {
        "ready_count": {"value": 1},
        "memory_usage": {"value": 9},
    }
    assert list(filter_metrics_json(data, names=["ready_count"]).keys()) == ["ready_count"]


def test_summarize_delivery_counters():
    data = {
        "total_messages_delivered": {"type": "counter", "value": 10},
        "ready_count": {"type": "gauge", "value": 2},
        "unrelated": {"value": 1},
    }
    s = summarize_delivery_counters(data)
    assert s["total_messages_delivered"] == 10
    assert s["ready_count"] == 2
    assert "unrelated" not in s
