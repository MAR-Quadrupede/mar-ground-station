import asyncio
from typing import Optional
from aiohttp import ClientError, ClientSession, ClientTimeout, web

from ..config import config

MAX_JPEG = 2 * 1024 * 1024
_session: Optional[ClientSession] = None
_session_loop: Optional[asyncio.AbstractEventLoop] = None


def _get_session() -> ClientSession:
    global _session, _session_loop
    loop = asyncio.get_running_loop()
    if _session is None or _session.closed or _session_loop is not loop:
        _session = ClientSession(timeout=ClientTimeout(total=2))
        _session_loop = loop
    return _session


async def close_camera_session() -> None:
    global _session, _session_loop
    if _session is not None and not _session.closed:
        await _session.close()
    _session = None
    _session_loop = None


async def camera_snapshot(request):
    side = request.match_info['side']
    if side not in ('left', 'right'):
        raise web.HTTPNotFound()
    return await read_camera(side)


async def read_camera(side):
    url = f'http://{config.ROVER_IP_HOST}:30080/snapshot_{side}.jpg'
    session = _get_session()
    try:
        async with session.get(url, allow_redirects=False) as upstream:
            if upstream.status != 200 or upstream.content_type != 'image/jpeg':
                raise web.HTTPBadGateway()
            frame = bytearray()
            async for chunk in upstream.content.iter_chunked(65536):
                frame.extend(chunk)
                if len(frame) > MAX_JPEG:
                    raise web.HTTPBadGateway()
            if not frame.startswith(b'\xff\xd8') or not frame.endswith(b'\xff\xd9'):
                raise web.HTTPBadGateway()
    except (ClientError, TimeoutError) as exc:
        raise web.HTTPBadGateway() from exc
    return web.Response(body=bytes(frame), content_type='image/jpeg', headers={'Cache-Control': 'no-store'})
