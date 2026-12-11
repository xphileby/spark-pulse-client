#!/usr/bin/env python3
"""Spark Pulse Client: one page that talks to whatever the cluster is serving (chat, pictures, video, speech,
transcription, music).

Serves index.html and passes three things through, so the browser needs no CORS:
  /pulse/deployments...           to Spark Pulse's /api/deployments...: GET (what runs, where, its log), POST to start a
                                  recipe and DELETE /pulse/deployments/<id> to stop a run
  /pulse/recipes, /pulse/nodes    GET only: what can be started, and on which machines
  /pulse/models/<id>/presence     GET only: which nodes hold a model's weights
  /node/<host>/<port>/v1/...      to that node's model API (a decision model's /v1/systemone too); <host> must be one of NODES. Also .../release_task and
                                  .../query_result, the two calls of ACE-Step's song jobs, which sit outside /v1
It also keeps finished clips, pictures, recordings and transcripts under /keep (a folder on this machine), because an
engine forgets its results when another model replaces it.
Replies are streamed as they arrive: a chat answer is server-sent events, a clip is megabytes."""
import collections, json, os, re, threading, time, urllib.parse, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'index.html')
KEEP = os.environ.get('KEEP', '/data')                       # finished clips and pictures, kept after the engine is gone
KEEP_ONE = 300 * 2**20                                       # one upload at most 300 MiB

# Settings: the environment (.env) gives the defaults; what the page's Settings form saved lies beside the kept media
# and wins. Read on every request, so a change needs no restart.
DEFAULTS = {
    'pulse': os.environ.get('PULSE', 'http://127.0.0.1:8100'),         # Spark Pulse's address
    'nodes': os.environ.get('NODES', '127.0.0.1'),      # machines whose model API may be reached
    'model_port': os.environ.get('MODEL_PORT', '8000'),                     # the port a model is started on
    'keep_files': os.environ.get('KEEP_FILES', '400'),                      # kept media: prune past this many files
    'keep_gb': os.environ.get('KEEP_GB', '10'),                             # ... or past this many GiB
}
HOSTNAME = r'[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?'

def check(raw):
    """Settings as the server uses them, from strings; raises ValueError naming the field that is wrong."""
    v = {k: str(raw.get(k, DEFAULTS[k])).strip() for k in DEFAULTS}
    if not re.fullmatch(r'https?://' + HOSTNAME + r'(:\d{1,5})?/?', v['pulse']): raise ValueError('pulse: expected http://host:port')
    nodes = [n.strip() for n in v['nodes'].split(',') if n.strip()]
    if not nodes or not all(re.fullmatch(HOSTNAME, n) for n in nodes): raise ValueError('nodes: expected addresses separated by commas')
    try: port, files, gb = int(v['model_port']), int(v['keep_files']), float(v['keep_gb'])
    except ValueError: raise ValueError('model_port, keep_files and keep_gb must be numbers') from None
    if not (0 < port < 65536 and 0 < files <= 100000 and 0 < gb <= 10000): raise ValueError('a number is out of range')
    return {'pulse': v['pulse'].rstrip('/'), 'nodes': nodes, 'model_port': port, 'keep_files': files, 'keep_gb': gb}

def settings():
    try: saved = json.load(open(os.path.join(KEEP, 'settings.json'), encoding='utf-8'))
    except (OSError, ValueError): saved = {}
    try: return check({**DEFAULTS, **(saved if isinstance(saved, dict) else {})})
    except ValueError: return check(DEFAULTS)                # a damaged file falls back to the defaults
NAME = re.compile(r'[A-Za-z0-9_-]{1,80}\.(mp4|jpg|png|wav|txt)')
TYPES = {'mp4': 'video/mp4', 'jpg': 'image/jpeg', 'png': 'image/png', 'wav': 'audio/wav', 'txt': 'text/plain; charset=utf-8'}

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
    cfg = settings(); items = kept(); total = 0
    for i, e in enumerate(items):
        total += e['size']
        if i >= cfg['keep_files'] or total > cfg['keep_gb'] * 2**30: drop(e['name'])

ACE_JOBS = ('release_task', 'query_result')             # ACE-Step's song jobs: start one, ask how it is going
RUN_ID = re.compile(r'/pulse/deployments/[0-9a-f]{6,40}')

# Telemetry: Spark Pulse answers /api/memory with each node's figures now (its agent reads them), and keeps no history of
# them, so this server samples it and keeps the last hour; the page then shows a full window as soon as it opens.
TELEMETRY_EVERY, TELEMETRY_KEEP = 5, 720
samples, latest = collections.deque(maxlen=TELEMETRY_KEEP), {}

def compact(raw, t):
    """One sample: per node the figures the charts draw. Absent stays None, never 0 (an unread node is not idle)."""
    out = {}
    for n in raw.get('nodes', []):
        g = (n.get('gpu') or [{}])[0]; cpu = n.get('cpu') or {}
        disks = {(d.get('total'), d.get('used')): d for d in n.get('disk') or []}     # one filesystem under several mounts
        d = next(iter(sorted(disks.values(), key=lambda d: d.get('mount') != '/')), {})
        ok = bool(n.get('reachable'))
        out[n.get('id') or n.get('address')] = {
            'name': n.get('name'), 'address': n.get('address'), 'ok': ok, 'error': n.get('error'),
            'gpu': g.get('utilization') if ok else None, 'temp': g.get('temperature') if ok else None, 'power': g.get('power_draw') if ok else None,
            'mem': cpu.get('used') if ok and cpu.get('total') else None, 'mem_total': cpu.get('total') or None,
            'disk': d.get('used') if ok else None, 'disk_total': d.get('total'), 'load': n.get('load_average_1m') if ok else None}
    return {'t': t, 'n': out}

def sample_forever():
    global latest
    while True:
        t = time.time()
        try:
            with urllib.request.urlopen(settings()['pulse'] + '/api/memory', timeout=20) as r: raw = json.load(r)
            samples.append(compact(raw, t)); latest = {'t': t, 'nodes': raw.get('nodes', [])}
        except (OSError, ValueError) as e: latest = {'t': t, 'error': f'Spark Pulse did not answer: {e}', 'nodes': latest.get('nodes', [])}
        time.sleep(max(1, TELEMETRY_EVERY - (time.time() - t)))

def target(method, path):
    """The upstream URL for a request, or None when it is not one of the things passed through. Spark Pulse is asked
    only for what the page needs: reading runs, recipes and nodes, starting a recipe, stopping one run."""
    cfg = settings(); PULSE, NODES = cfg['pulse'], cfg['nodes']
    if path.startswith('/pulse/'):
        bare = path.split('?')[0]
        ok = (method == 'GET' and (path.startswith('/pulse/deployments') or path in ('/pulse/recipes', '/pulse/nodes')
                                   or bare.startswith('/pulse/models/') and bare.endswith('/presence') and '..' not in bare)
              or method == 'POST' and path == '/pulse/deployments'
              or method == 'DELETE' and RUN_ID.fullmatch(path))
        return PULSE + '/api/' + path[len('/pulse/'):] if ok else None
    p = path.split('/', 4)                      # '', 'node', host, port, 'v1/...'
    if len(p) == 5 and p[1] == 'node' and p[2] in NODES and p[3].isdigit() and (p[4].startswith('v1/') or p[4] in ACE_JOBS):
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
        pulse = settings()['pulse']
        if url.startswith(pulse + '/'): req.add_header('Origin', pulse)   # Spark Pulse refuses a change from a foreign origin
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
        if not NAME.fullmatch(name): return self.reply(400, 'text/plain', b'name must be letters, digits, - or _ and end in .mp4, .jpg, .png, .wav or .txt')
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

    def settings(self):
        """GET /settings: {values, defaults}. POST /settings with a JSON object saves it; an empty object goes back to the defaults."""
        path = os.path.join(KEEP, 'settings.json')
        if self.command == 'POST':
            try:
                raw = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                if not isinstance(raw, dict): raise ValueError('expected an object')
                if raw: check({**DEFAULTS, **raw}); json.dump({k: str(raw[k]) for k in DEFAULTS if k in raw}, open(path, 'w', encoding='utf-8'))
                elif os.path.exists(path): os.remove(path)
            except ValueError as e: return self.reply(400, 'text/plain', str(e).encode())
        show = lambda c: {**c, 'nodes': ','.join(c['nodes'])}
        self.reply(200, 'application/json', json.dumps({'values': show(settings()), 'defaults': show(check(DEFAULTS))}).encode())

    def telemetry(self):
        """GET /telemetry?since=<unix seconds>: {every, samples newer than since, latest full answer}."""
        try: since = float(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get('since', ['0'])[0])
        except ValueError: since = 0
        body = {'every': TELEMETRY_EVERY, 'samples': [s for s in list(samples) if s['t'] > since], 'latest': latest}
        self.reply(200, 'application/json', json.dumps(body).encode())

    def route(self):
        if self.path.split('?')[0] == '/telemetry' and self.command == 'GET': return self.telemetry()
        if self.path == '/settings' and self.command in ('GET', 'POST'): return self.settings()
        if self.path == '/keep' or self.path.startswith('/keep/') or self.path.startswith('/keep?'): return self.keep()
        self.proxy()

    def do_GET(self):
        if self.path.split('?')[0] in ('/', '/index.html'):
            body = open(PAGE, 'rb').read()
            self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store'); self.end_headers(); return self.wfile.write(body)   # always the deployed page
        self.route()
    do_POST = do_DELETE = route
    def log_message(self, *a): pass

def demo():
    import tempfile
    global KEEP
    KEEP = tempfile.mkdtemp(); PULSE = settings()['pulse']
    assert target('GET', '/pulse/deployments') == PULSE + '/api/deployments'
    assert target('GET', '/pulse/deployments/abc/logs?tail=50') == PULSE + '/api/deployments/abc/logs?tail=50'
    assert target('POST', '/pulse/deployments') == PULSE + '/api/deployments'
    assert target('DELETE', '/pulse/deployments/93097beccb73') == PULSE + '/api/deployments/93097beccb73'
    assert target('DELETE', '/pulse/deployments') is None and target('DELETE', '/pulse/deployments/../models/x') is None
    assert target('POST', '/pulse/deployments/abc123/x') is None and target('DELETE', '/pulse/recipes') is None
    assert target('GET', '/pulse/recipes') and target('GET', '/pulse/nodes')
    assert target('GET', '/pulse/models/a%2Fb/presence?nodes=10.1.2.4').endswith('/api/models/a%2Fb/presence?nodes=10.1.2.4')
    assert target('GET', '/pulse/models/a%2Fb') is None and target('DELETE', '/pulse/models/a%2Fb/presence') is None
    assert target('GET', '/pulse/models/../settings/presence') is None and target('POST', '/pulse/models/a/presence') is None
    assert target('GET', '/pulse/settings') is None and target('POST', '/pulse/recipes') is None and target('POST', '/pulse/models/download') is None
    assert target('POST', '/node/127.0.0.1/8000/v1/chat/completions') == 'http://127.0.0.1:8000/v1/chat/completions'
    assert target('GET', '/node/10.0.0.1/8000/v1/models') is None          # not one of ours
    assert target('GET', '/node/127.0.0.1/8000/metrics') is None      # only the model API
    assert target('GET', '/node/127.0.0.1/80x/v1/models') is None
    assert target('POST', '/node/127.0.0.1/8001/release_task') == 'http://127.0.0.1:8001/release_task'   # ACE-Step's jobs
    assert target('POST', '/node/127.0.0.1/8001/query_result') and target('GET', '/node/127.0.0.1/8001/v1/audio?path=/a.wav')
    assert target('POST', '/node/127.0.0.1/8001/release_task/x') is None and target('GET', '/node/127.0.0.1/8001/health') is None
    assert NAME.fullmatch('speech-1.wav') and NAME.fullmatch('heard-1.txt') and not NAME.fullmatch('x.wav.json')
    assert target('POST', '/node/127.0.0.1/8020/v1/systemone') == 'http://127.0.0.1:8020/v1/systemone'   # a decision model's questions
    assert NAME.fullmatch('decision-1.txt')
    json.dump({'keep_files': '2', 'pulse': 'http://10.1.2.3:9000/', 'nodes': '10.1.2.4'}, open(os.path.join(KEEP, 'settings.json'), 'w'))
    assert settings()['keep_files'] == 2 and target('GET', '/pulse/nodes') == 'http://10.1.2.3:9000/api/nodes'
    assert target('GET', '/node/10.1.2.4/8000/v1/models') and target('GET', '/node/127.0.0.1/8000/v1/models') is None
    for bad in ({'pulse': 'ftp://x'}, {'pulse': 'http://a b'}, {'nodes': ''}, {'nodes': 'a;rm'}, {'model_port': '0'}, {'keep_gb': 'x'}):
        try: check({**DEFAULTS, **bad}); raise AssertionError(bad)
        except ValueError: pass
    assert NAME.fullmatch('clip_1-a.mp4') and not NAME.fullmatch('../x.mp4') and not NAME.fullmatch('a.sh') and not NAME.fullmatch('a.mp4.json')
    for i, n in enumerate(('a.mp4', 'b.jpg', 'c.png')):
        open(os.path.join(KEEP, n), 'wb').write(b'x'); json.dump({'i': i}, open(os.path.join(KEEP, n + '.json'), 'w')); os.utime(os.path.join(KEEP, n), (i, i))
    assert [e['name'] for e in kept()] == ['c.png', 'b.jpg', 'a.mp4'] and kept()[0]['meta'] == {'i': 2}
    prune(); assert [e['name'] for e in kept()] == ['c.png', 'b.jpg'] and not os.path.exists(os.path.join(KEEP, 'a.mp4.json'))
    raw = {'nodes': [{'id': 'a', 'name': 'one', 'reachable': True, 'gpu': [{'utilization': 96.0, 'temperature': 77.0, 'power_draw': 93.0}],
                      'cpu': {'total': 124608, 'used': 58445}, 'disk': [{'mount': '/home', 'total': 10, 'used': 7}, {'mount': '/', 'total': 10, 'used': 7}]},
                     {'id': 'b', 'name': 'two', 'reachable': False, 'gpu': [], 'cpu': {'total': 0}, 'disk': [], 'error': 'no agent'}]}
    c = compact(raw, 1.0)['n']
    assert c['a']['gpu'] == 96.0 and c['a']['mem'] == 58445 and c['a']['disk'] == 7 and c['a']['disk_total'] == 10
    assert c['b']['gpu'] is None and c['b']['mem'] is None and not c['b']['ok']        # unread is not idle
    print('ok')

if __name__ == '__main__':
    if os.environ.get('DEMO'): demo()
    else:
        threading.Thread(target=sample_forever, daemon=True).start()
        ThreadingHTTPServer(('0.0.0.0', int(os.environ.get('PORT', 8090))), H).serve_forever()
