#!/usr/bin/env python3
import argparse
import json
import ssl
import time
from datetime import datetime
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def run():
    parser = argparse.ArgumentParser(description='Monitor Ground Station in sola lettura')
    parser.add_argument('--host', choices=['100.123.101.11', '192.168.42.1', '192.168.188.166'], default='100.123.101.11')
    parser.add_argument('--ca', required=True, help='Certificato CA pubblico della GS')
    args = parser.parse_args()
    watch(args.host, args.ca)


def watch(host, ca):
    tls = ssl.create_default_context(cafile=ca)
    opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=tls))
    print('Monitor GS · sola lettura · ricezione rover e latenza comando non confermate', flush=True)
    previous = None
    while True:
        probe = ''
        try:
            started = time.monotonic()
            with opener.open(f'https://{host}:8000/api/status', timeout=2) as response:
                sample = summarize(json.load(response))
            probe = f' | Richiesta stato Mac↔GS: {(time.monotonic() - started) * 1000:.0f} ms'
        except (OSError, ValueError, KeyError) as error:
            sample = ('offline', f'GS non disponibile: {error}')
        if sample != previous:
            print(sample[1] + probe, flush=True)
            previous = sample
        time.sleep(0.35)


def summarize(data):
    metrics = data['commander_metrics']
    stamp = metrics['last_command_time']
    transport = data['active_transport']
    fsm = data['telemetry']['fsm']['state']
    client_count = metrics['connected_clients']
    when = datetime.fromtimestamp(stamp).strftime('%H:%M:%S.%f')[:-3] if stamp else '—'
    text = (f'{when} | Ultimo comando GS: {metrics["last_command"]!r} '
            f'({metrics["last_source"]!r}) | Link: {transport} | Rover: {fsm} | Client: {client_count}')
    return (stamp, text)


if __name__ == '__main__':
    try:
        run()
    except KeyboardInterrupt:
        print('\nMonitor fermato.')
