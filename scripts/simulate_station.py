#!/usr/bin/env python3
import argparse
import hmac
import os
import secrets
import ssl
import time

from aiohttp import web


class Simulator:
    def __init__(self):
        self.key = os.environ.get('MAR_SIM_KEY') or secrets.token_hex(32)
        self.stopped = False
        self.count = 0

    def authorized(self, value):
        return isinstance(value, str) and hmac.compare_digest(value.encode(), f'Bearer {self.key}'.encode())

    async def socket(self, request):
        ws = web.WebSocketResponse(max_msg_size=4096)
        await ws.prepare(request)
        try:
            first = await ws.receive_json(timeout=3)
            if first.get('type') != 'AUTH' or not self.authorized(first.get('authorization')):
                await ws.close(code=1008)
                return ws
            async for message in ws:
                if message.type == web.WSMsgType.TEXT:
                    await self.handle(ws, message.json())
        except (ValueError, AttributeError, TimeoutError, TypeError):
            await ws.close(code=1008)
        return ws

    async def handle(self, ws, packet):
        start = time.perf_counter_ns()
        kind = packet.get('type')
        if kind == 'HEARTBEAT':
            await ws.send_json({'type': 'PONG'})
            await ws.send_json({'topic': 'mar/hardware/status', 'data': {'motion_connected': True, 'timestamp': time.time()}})
            await ws.send_json({'topic': 'mar/fsm/state', 'data': {'state': self.state, 'reason': 'SIMULATORE MAC · nessun hardware'}})
        elif kind in ('MOTION_CMD', 'ESTOP'):
            data = packet.get('data') or {}
            self.record('ESTOP' if kind == 'ESTOP' else data.get('cmd'), data.get('param'), start)

    @property
    def state(self):
        return 'EMERGENCY_STOP' if self.stopped else 'IDLE'

    def record(self, cmd, param, start):
        if cmd == 'ESTOP':
            self.stopped = True
        self.count += 1
        result = 'bloccato' if self.stopped and cmd not in ('ESTOP', 'STOP') else 'registrato'
        elapsed = (time.perf_counter_ns() - start) / 1e6
        print(f'SIM #{self.count} | {time.strftime("%H:%M:%S")} | {str(cmd)[:48]!r} {str(param)[:32]!r} | {result} | elaborazione locale {elapsed:.3f} ms', flush=True)

    async def session(self, request):
        if not self.authorized(request.headers.get('Authorization')):
            raise web.HTTPUnauthorized()
        return web.json_response({'authenticated': True})

    async def health(self, request):
        return web.json_response({'service': 'mar-ground-station', 'status': 'healthy',
                                  'active_transport': 'IP', 'simulation': True})

    async def rearm(self, request):
        if not self.authorized(request.headers.get('Authorization')):
            raise web.HTTPUnauthorized()
        if not self.stopped:
            raise web.HTTPConflict(text='Nessun arresto simulato da riarmare')
        self.stopped = False
        self.record('REARM_SIM', None, time.perf_counter_ns())
        return web.json_response({'simulation': True, 'state': 'IDLE'})

    async def estop(self, request):
        if not self.authorized(request.headers.get('Authorization')):
            raise web.HTTPUnauthorized()
        self.record('ESTOP', None, time.perf_counter_ns())
        return web.json_response({'success': True})

    def app(self):
        app = web.Application(client_max_size=4096)
        app.add_routes([web.get('/health', self.health), web.get('/api/status', self.health),
                        web.post('/api/operator/session', self.session), web.post('/api/estop', self.estop),
                        web.post('/api/simulator/rearm', self.rearm), web.get('/', self.socket)])
        return app


def main():
    parser = argparse.ArgumentParser(description='Simulatore isolato: nessun collegamento al rover')
    parser.add_argument('--bind', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=18443)
    parser.add_argument('--cert', required=True)
    parser.add_argument('--key', required=True)
    args = parser.parse_args()
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(args.cert, args.key)
    sim = Simulator()
    print('SIMULATORE MAC · nessun collegamento a rover, radio o motori', flush=True)
    web.run_app(sim.app(), host=args.bind, port=args.port, ssl_context=tls, access_log=None)


if __name__ == '__main__':
    main()
