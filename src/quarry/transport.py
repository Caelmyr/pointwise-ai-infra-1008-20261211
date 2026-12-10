from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from json import dumps, loads

from .workspace import ROUTES, dispatch, open_store

MAX_BODY = 16 * 1024 * 1024


def handler_for(path):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, value):
            packed = dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(packed)))
            self.end_headers()
            self.wfile.write(packed)

        def do_GET(self):
            if self.path == '/routes':
                self.respond(200, {'POST': ['/api/' + route for route in sorted(ROUTES)]})
            elif self.path == '/healthz':
                with open_store(path) as db:
                    db.execute('SELECT 1').fetchone()
                self.respond(200, {'status': 'ready'})
            else:
                self.respond(404, {'error': 'unknown resource'})

        def do_POST(self):
            action = self.path.removeprefix('/api/')
            if not self.path.startswith('/api/') or action not in ROUTES:
                self.respond(404, {'error': 'unknown operation'})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= MAX_BODY:
                    raise ValueError('invalid body length')
                body = loads(self.rfile.read(length))
                with open_store(path) as db:
                    result = dispatch(db, action, body)
            except (KeyError, TypeError, ValueError) as error:
                self.respond(400, {'error': str(error)})
                return
            self.respond(200, result)
    return Handler


def serve(path, address, port):
    with ThreadingHTTPServer((address, port), handler_for(path)) as server:
        server.serve_forever()
