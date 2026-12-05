"""Pokretanje sistemskih komandi iz modula (async, sa timeout-om)."""

from __future__ import annotations

import asyncio
import logging

from .errors import ActionFailed

log = logging.getLogger(__name__)


async def run(cmd: list[str], timeout: float = 10.0) -> str:
    """Pokreće komandu i vraća njen stdout.

    Ako komanda ne postoji, ne završi na vrijeme ili vrati grešku, baca ActionFailed
    sa porukom koja se može prikazati na telefonu.
    """
    log.debug("pokrećem: %s", " ".join(cmd))
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, stdin=asyncio.subprocess.DEVNULL
        )
    except FileNotFoundError:
        raise ActionFailed(f"komanda '{cmd[0]}' nije instalirana") from None
    except OSError as e:
        raise ActionFailed(f"ne mogu pokrenuti '{cmd[0]}': {e}") from None
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise ActionFailed(f"komanda '{cmd[0]}' nije završila za {timeout:g} s") from None
    except asyncio.CancelledError:
        # Zahtjev je otkazan (telefon se odspojio, istekao rok dispečera): komanda ne
        # smije ostati da radi sama.
        if proc.returncode is None:
            log.info("otkazano, gasim: %s", " ".join(cmd))
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await asyncio.shield(proc.wait())
            except asyncio.CancelledError:
                pass
        raise
    if proc.returncode != 0:
        detail = stderr.decode(errors="replace").strip() or stdout.decode(errors="replace").strip()
        raise ActionFailed(f"'{' '.join(cmd)}' nije uspjela (kod {proc.returncode}): {detail or 'bez poruke'}")
    return stdout.decode(errors="replace")
