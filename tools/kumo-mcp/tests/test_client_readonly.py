import pytest

from kumo_mcp.client import KumoClient, ReadOnlyError


@pytest.mark.asyncio
async def test_readonly_blocks_inject():
    c = KumoClient(read_only=True)
    with pytest.raises(ReadOnlyError):
        await c.inject_v1(
            {
                "envelope_sender": "a@example.com",
                "content": "Subject: x\n\ny",
                "recipients": [{"email": "b@example.com"}],
            }
        )


@pytest.mark.asyncio
async def test_readonly_allows_metrics_path_setup():
    c = KumoClient(read_only=True, endpoint="http://127.0.0.1:9")
    # Does not raise on construction / require_write for reads
    assert c.read_only is True
