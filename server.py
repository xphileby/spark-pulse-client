#!/usr/bin/env python3
"""One page for the cluster's image model, no chat model involved: serves index.html and passes /v1/* to the engine,
so the browser needs no CORS. UPSTREAM is the OpenAI-compatible server (the model on spark-1)."""
import os, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

UPSTREAM = os.environ.get('UPSTREAM', 'http://192.168.200.52:8000').rstrip('/')
PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index.html')

class H(BaseHTTPRequestHandler):
    def reply(self, code, ctype, body):
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def proxy(self):
        if not self.path.startswith('/v1/'): return self.reply(404, 'text/plain', b'not found')   # only the engine's API goes through
        n = int(self.headers.get('Content-Length') or 0)
        req = urllib.request.Request(UPSTREAM + self.path, data=self.rfile.read(n) if n else None, method=self.command)
        if self.headers.get('Content-Type'): req.add_header('Content-Type', self.headers['Content-Type'])
        try:
            with urllib.request.urlopen(req, timeout=1200) as r: return self.reply(r.status, r.headers.get('Content-Type', 'application/json'), r.read())
        except urllib.error.HTTPError as e: return self.reply(e.code, e.headers.get('Content-Type', 'text/plain'), e.read())
        except OSError as e: return self.reply(502, 'text/plain', f'engine not reachable at {UPSTREAM}: {e}'.encode())

    def do_GET(self):
        if self.path in ('/', '/index.html'): return self.reply(200, 'text/html; charset=utf-8', open(PAGE, 'rb').read())
        self.proxy()
    do_POST = proxy
    def log_message(self, *a): pass

if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', 8090))), H).serve_forever()
