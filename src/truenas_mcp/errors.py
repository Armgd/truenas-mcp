from __future__ import annotations


class TrueNASError(Exception):
    def __init__(self, message: str, *, code: int | None = None, data: object = None) -> None:
        super().__init__(message)
        self.code = code
        self.data = data


class AuthError(TrueNASError):
    pass


class ValidationError(TrueNASError):
    pass


class NotFoundError(TrueNASError):
    pass


class JobError(TrueNASError):
    pass


class TransportError(TrueNASError):
    pass


_CODE_MAP: dict[int, type[TrueNASError]] = {
    -32001: AuthError,
    -32002: ValidationError,
}


def from_jsonrpc_error(code: int, message: str, data: object = None) -> TrueNASError:
    cls = _CODE_MAP.get(code, TrueNASError)
    return cls(message, code=code, data=data)
