#!/usr/bin/env python3
"""Spark Pulse Client: one page that talks to whatever the cluster is serving (chat, pictures, video).

Serves index.html and passes three things through, so the browser needs no CORS:
  /pulse/deployments...           GET only, to Spark Pulse's /api/deployments... (what runs, where, and its log)
  /node/<host>/<port>/v1/...      to that node's model API; <host> must be one of NODES
It also keeps finished clips and pictures under /keep (a folder on this machine), because an engine forgets its clips
when another model replaces it.
Replies are streamed as they arrive: a chat answer is server-sent events, a clip is megabytes."""
import json, os, re, urllib.parse, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

PULSE = os.environ.get('PULSE', 'http://192.168.200.52:8100').rstrip('/')
NODES = set(os.environ.get('NODES', '192.168.200.52,192.168.200.70').split(','))
PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index.html')
KEEP = os.environ.get('KEEP', '/data')                       # finished clips and pictures, kept after the engine is gone
KEEP_FILES, KEEP_BYTES, KEEP_ONE = 400, 10 * 2**30, 300 * 2**20   # prune past 400 files or 10 GiB; one upload at most 300 MiB
NAME = re.compile(r'[A-Za-z0-9_-]{1,80}\.(mp4|jpg|png)')
TYPES = {'mp4': 'video/mp4', 'jpg': 'image/jpeg', 'png': 'image/png'}

def kept():
    """Kept media, newest first: [{name, size, time, meta}]. meta is whatever the page stored beside the file."""
    out = []
    for n in os.listdir(KEEP):
        if not NAME.fullmatch(n): continue
        st = os.stat(os.path.join(KEEP, n)); meta = {}
        try: meta = json.load(open(os.path.join(KEEP, n + '.json'), encoding='utf-8'))
        except (OSError, ValueError): pass
        out.append({'name': n, 'size': st.st_size, 'time': int(st.st_mtime), 'meta': meta})
    return sorted(out, key=lambda e: -e['time'])

def drop(name):
    for f in (name, name + '.json'):
        try: os.remove(os.path.join(KEEP, f))
        except OSError: pass

def prune():
    items = kept(); total = 0
    for i, e in enumerate(items):
        total += e['size']
        if i >= KEEP_FILES or total > KEEP_BYTES: drop(e['name'])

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

    def keep(self):
        """GET /keep lists; GET /keep/<name> serves; POST /keep/<name>?meta=<json> stores the body; DELETE /keep/<name> removes."""
        u = urllib.parse.urlsplit(self.path); name = u.path[len('/keep/'):]
        if self.command == 'GET' and not name: return self.reply(200, 'application/json', json.dumps(kept()).encode())
        if not NAME.fullmatch(name): return self.reply(400, 'text/plain', b'name must be letters, digits, - or _ and end in .mp4, .jpg or .png')
        path = os.path.join(KEEP, name)
        if self.command == 'GET':
            try: return self.reply(200, TYPES[name.rsplit('.', 1)[1]], open(path, 'rb').read())
            except OSError: return self.reply(404, 'text/plain', b'not kept')
        if self.command == 'DELETE': drop(name); return self.reply(200, 'application/json', b'{}')
        n = int(self.headers.get('Content-Length') or 0)
        if not 0 < n <= KEEP_ONE: return self.reply(413, 'text/plain', b'empty or too large')
        with open(path + '.part', 'wb') as f: f.write(self.rfile.read(n))
        os.replace(path + '.part', path)
        try: meta = json.loads(urllib.parse.parse_qs(u.query).get('meta', ['{}'])[0])
        except ValueError: meta = {}
        json.dump(meta if isinstance(meta, dict) else {}, open(path + '.json', 'w', encoding='utf-8'))
        prune(); self.reply(200, 'application/json', b'{}')

    def route(self):
        if self.path == '/keep' or self.path.startswith('/keep/') or self.path.startswith('/keep?'): return self.keep()
        if self.command == 'DELETE': return self.reply(404, 'text/plain', b'not found')
        self.proxy()

    def do_GET(self):
        if self.path in ('/', '/index.html'): return self.reply(200, 'text/html; charset=utf-8', open(PAGE, 'rb').read())
        self.route()
    do_POST = do_DELETE = route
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
    import tempfile
    global KEEP, KEEP_FILES
    KEEP = tempfile.mkdtemp(); KEEP_FILES = 2
    assert NAME.fullmatch('clip_1-a.mp4') and not NAME.fullmatch('../x.mp4') and not NAME.fullmatch('a.sh') and not NAME.fullmatch('a.mp4.json')
    for i, n in enumerate(('a.mp4', 'b.jpg', 'c.png')):
        open(os.path.join(KEEP, n), 'wb').write(b'x'); json.dump({'i': i}, open(os.path.join(KEEP, n + '.json'), 'w')); os.utime(os.path.join(KEEP, n), (i, i))
    assert [e['name'] for e in kept()] == ['c.png', 'b.jpg', 'a.mp4'] and kept()[0]['meta'] == {'i': 2}
    prune(); assert [e['name'] for e in kept()] == ['c.png', 'b.jpg'] and not os.path.exists(os.path.join(KEEP, 'a.mp4.json'))
    print('ok')

if __name__ == '__main__':
    if os.environ.get('DEMO'): demo()
    else: ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', 8090))), H).serve_forever()
