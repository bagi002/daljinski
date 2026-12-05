"""proc.run: otkazan zahtjev ne smije ostaviti komandu da radi."""

import asyncio
import os

from bt_remote.proc import run


async def test_cancel_kills_process(tmp_path):
    pidfile = tmp_path / "pid"
    task = asyncio.create_task(run(["sh", "-c", f"echo $$ > {pidfile}; exec sleep 30"], timeout=60))
    for _ in range(100):
        if pidfile.exists() and pidfile.read_text().strip():
            break
        await asyncio.sleep(0.02)
    pid = int(pidfile.read_text())
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    else:
        raise AssertionError("CancelledError nije proslijeđen")
    try:
        os.kill(pid, 0)
        alive = True
    except ProcessLookupError:
        alive = False
    assert not alive, "komanda i dalje radi poslije otkazivanja"
