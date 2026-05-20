import pytest

from truenas_mcp.client import TrueNASClient
from truenas_mcp.errors import JobError


@pytest.mark.asyncio
async def test_call_job_returns_result_on_success(fake_nas) -> None:
    fake_nas.respond("pool.dataset.delete", 42)
    fake_nas.respond("core.job_wait", {"state": "SUCCESS", "result": "deleted"})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        out = await client.call_job("pool.dataset.delete", ["tank/foo"])
        assert out == "deleted"
        methods = [m for m, _ in fake_nas.calls]
        assert methods[-2:] == ["pool.dataset.delete", "core.job_wait"]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_call_job_raises_on_failure(fake_nas) -> None:
    fake_nas.respond("svc.do", 7)
    fake_nas.respond("core.job_wait",
                     {"state": "FAILED", "error": "disk busy",
                      "exc_info": {"type": "RuntimeError"}})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        with pytest.raises(JobError) as exc:
            await client.call_job("svc.do")
        assert "disk busy" in str(exc.value)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_call_job_when_method_returns_non_job(fake_nas) -> None:
    fake_nas.respond("svc.do", {"already": "done"})
    client = TrueNASClient(fake_nas.url, api_key="x", verify_tls=False)
    await client.connect()
    try:
        out = await client.call_job("svc.do")
        assert out == {"already": "done"}
    finally:
        await client.close()
