"""Greške koje se vraćaju telefonu. Modul baci jednu od ovih i dispečer je pretvori u odgovor."""


class RemoteError(Exception):
    code = "internal"

    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class BadRequest(RemoteError):
    """Poruka nije ispravan zahtjev (neispravan JSON, nedostaju polja...)."""

    code = "bad_request"


class UnknownAction(RemoteError):
    code = "unknown_action"


class BadArgs(RemoteError):
    code = "bad_args"


class NotReady(RemoteError):
    """Akcija trenutno nije moguća (npr. Chrome nije pokrenut)."""

    code = "not_ready"


class ActionFailed(RemoteError):
    """Akcija je pokušana, ali nije uspjela (npr. komanda vratila grešku)."""

    code = "failed"
