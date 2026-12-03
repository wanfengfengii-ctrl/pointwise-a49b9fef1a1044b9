import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from desk.service import RehearsalService
from desk.storage import BusinessError, RehearsalStore


_WRITES = {
    '/freeze': ('title', 'notes'),
    '/open': ('edition_id',),
    '/change': ('session_id', 'edition_id', 'beat'),
    '/beat': ('session_id', 'beat'),
    '/release': ('session_id', 'touch_id'),
    '/close': ('session_id',),
    '/duet': ('request_id', 'left', 'right'),
}
_READS = {'/status': 'change_id', '/report': 'report_id', '/duet': 'duet_id'}
_OPERATIONS = {('/duet', 'POST'): 'duet_open', ('/duet', 'GET'): 'duet_get'}


class RehearsalHandler(BaseHTTPRequestHandler):
    def _reply(self, status, payload):
        data = json.dumps(payload, ensure_ascii=True).encode('ascii')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_request(self, code='-', size='-'):
        if str(code).startswith('5'):
            super().log_request(code, size)

    def _body(self, required):
        size = int(self.headers.get('Content-Length', '0'))
        if size <= 0:
            raise ValueError('a JSON body is required')
        body = json.loads(self.rfile.read(size).decode('utf-8'))
        if not isinstance(body, dict) or set(body) != set(required):
            raise ValueError('body must contain exactly ' + ', '.join(required))
        return body

    def _query(self, raw, field):
        query = parse_qs(raw, keep_blank_values=True, strict_parsing=True)
        if set(query) != {field} or len(query[field]) != 1:
            raise ValueError(f'query needs one {field}')
        value = query[field][0]
        if not value.isascii() or not value.isdecimal():
            raise ValueError(f'{field} must be a decimal integer')
        return {field: int(value)}

    def _dispatch(self, method):
        try:
            url = urlsplit(self.path)
            if url.path == '/ready':
                if method != 'GET':
                    raise BusinessError(405, 'method_not_allowed', 'method is not supported on this path')
                if url.query:
                    raise ValueError('readiness does not take query fields')
                self._reply(200, {'ready': True})
                return
            if url.path in _WRITES and method == 'POST':
                if url.query:
                    raise ValueError('write requests take their fields in the body')
                params = self._body(_WRITES[url.path])
            elif url.path in _READS and method == 'GET':
                params = self._query(url.query, _READS[url.path])
            elif url.path in _WRITES or url.path in _READS:
                raise BusinessError(405, 'method_not_allowed', 'method is not supported on this path')
            else:
                raise BusinessError(404, 'route_not_found', 'route was not found')
        except ValueError as error:
            self._reply(400, {'error': {'code': 'invalid_request', 'message': str(error)}})
            return
        except BusinessError as error:
            self._reply(error.status, {'error': {'code': error.code, 'message': str(error)}})
            return

        operation_name = _OPERATIONS.get((url.path, method), url.path[1:])
        operation = getattr(self.server.service, operation_name)
        try:
            result = operation(**params)
        except BusinessError as error:
            self._reply(error.status, {'error': {'code': error.code, 'message': str(error)}})
        else:
            self._reply(200, result)

    def do_POST(self):
        self._dispatch('POST')

    def do_GET(self):
        self._dispatch('GET')


class RehearsalHTTPServer(ThreadingHTTPServer):
    def __init__(self, service, port):
        self.service = service
        super().__init__(('127.0.0.1', port), RehearsalHandler)


def serve(service, port=0):
    return RehearsalHTTPServer(service, port)


def main():
    parser = argparse.ArgumentParser(description='Run the rehearsal JSON service on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--host', choices=('127.0.0.1',), default='127.0.0.1', help='fixed listener address')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    service = RehearsalService(RehearsalStore(args.db))
    with serve(service, args.port) as server:
        print(json.dumps({'port': server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == '__main__':
    main()
