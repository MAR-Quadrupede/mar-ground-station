import os
import secrets
import ssl

from aiohttp import web


def operator_tls():
    cert = os.getenv("GS_TLS_CERT")
    key = os.getenv("GS_TLS_KEY")
    if not cert and not key:
        return None
    if not cert or not key:
        raise ValueError("Configure both GS_TLS_CERT and GS_TLS_KEY")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    return context


def operator_provisioned():
    return len(os.getenv("GS_OPERATOR_KEY", "")) >= 32


def valid_operator(header):
    key = os.getenv("GS_OPERATOR_KEY", "")
    if not isinstance(header, str):
        return False
    candidate = header.encode("utf-8")
    return operator_provisioned() and secrets.compare_digest(candidate, b"Bearer " + key.encode("utf-8"))


@web.middleware
async def require_operator(request, handler):
    if request.method == "POST" or request.path.startswith("/api/camera/"):
        if not request.secure or not operator_provisioned():
            raise web.HTTPServiceUnavailable(text="Operator access not provisioned over TLS")
        if not valid_operator(request.headers.get("Authorization")):
            raise web.HTTPUnauthorized()
    return await handler(request)
