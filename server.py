#!/usr/bin/env python3
"""Spark Client: one page that talks to whatever the cluster is serving (chat, pictures, video).

Serves index.html and passes three things through, so the browser needs no CORS:
  /pulse/deployments...           GET only, to Spark Pulse's /api/deployments... (what runs, where, and its log)
  /node/<host>/<port>/v1/...      to that node's model API; <host> must be one of NODES
Replies are streamed as they arrive: a chat answer is server-sent events, a clip is megabytes."""
import os, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

PULSE = os.environ.get('PULSE', 'http://192.168.200.52:8100').rstrip('/')
NODES = set(os.environ.get('NODES', '192.168.200.52,192.168.200.70').split(','))
PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index.html')

def target(method, path):
    """The upstream URL for a request, or None when it is not one of the two things passed through."""
    if path.startswith('/pulse/deployments') and method == 'GET':
        return PULSE + '/api/' + path[len('/pulse/'):]
    p = path.split('/', 4)                      # '', 'node', host, port, 'v1/...'
    if len(p) == 5 and p[1] == 'node' and p[2] in NODES and p[3].isdigit() and p[4].startswith('v1/'):
        return f'http://{p[2]}:{p[3]}/{p[4]}'
    return None

class H(BaseHTTPRequestHandler):
    def reply(self, code, ctype, body):
        self.send_response(code); self.send_header('Content-Type', ctype); self.send_header('Content-Length', str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def proxy(self):
        url = target(self.command, self.path)
        if not url: return self.reply(404, 'text/plain', b'not found')
        n = int(self.headers.get('Content-Length') or 0)
        req = urllib.request.Request(url, data=self.rfile.read(n) if n else None, method=self.command)
        if self.headers.get('Content-Type'): req.add_header('Content-Type', self.headers['Content-Type'])
        try: r = urllib.request.urlopen(req, timeout=3600)
        except urllib.error.HTTPError as e: r = e           # an error answer is still an answer to pass on
        except OSError as e: return self.reply(502, 'text/plain', f'not reachable: {url}: {e}'.encode())
        with r:
            # HTTP/1.0 reply with no length: the body ends when we close, so chunks reach the browser as they come.
            self.send_response(r.status); self.send_header('Content-Type', r.headers.get('Content-Type', 'application/json'))
            self.send_header('Cache-Control', 'no-store'); self.end_headers()
            try:
                while chunk := r.read1(65536): self.wfile.write(chunk); self.wfile.flush()
            except OSError: pass                              # the browser went away (Stop pressed)

    def do_GET(self):
        if self.path in ('/', '/index.html'): return self.reply(200, 'text/html; charset=utf-8', open(PAGE, 'rb').read())
        self.proxy()
    do_POST = proxy
    def log_message(self, *a): pass

def demo():
    assert target('GET', '/pulse/deployments') == PULSE + '/api/deployments'
    assert target('GET', '/pulse/deployments/abc/logs?tail=50') == PULSE + '/api/deployments/abc/logs?tail=50'
    assert target('POST', '/pulse/deployments') is None and target('DELETE', '/pulse/deployments/abc') is None
    assert target('GET', '/pulse/settings') is None
    assert target('POST', '/node/192.168.200.52/8000/v1/chat/completions') == 'http://192.168.200.52:8000/v1/chat/completions'
    assert target('GET', '/node/10.0.0.1/8000/v1/models') is None          # not one of ours
    assert target('GET', '/node/192.168.200.52/8000/metrics') is None      # only the model API
    assert target('GET', '/node/192.168.200.52/80x/v1/models') is None
    print('ok')

if __name__ == '__main__':
    if os.environ.get('DEMO'): demo()
    else: ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', 8090))), H).serve_forever()
