import argparse
import importlib.util
import json
import os
import re
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
os.environ.setdefault('ZSMJ_NO_LOCK', '1')
sys.path.insert(0, ROOT)
DEFAULT_CLIENT_VERSION = 'WebGL_2022-0.16.303'


def load_ic():
    spec = importlib.util.spec_from_file_location(
        'ic_fetch', os.path.join(ROOT, 'majsoul_interceptor.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ic = load_ic()


def build_frame(method, payload, seq):
    if not method.startswith('.'):
        method = '.' + method
    wrapper = ic._pb_bytes_field(1, method.encode('utf-8')) + ic._pb_bytes_field(2, payload)
    return bytes([ic.MSG_KIND_REQUEST]) + struct.pack('<H', seq & 0xFFFF) + wrapper


def err_text(resp_payload):
    f = ic._parse_protobuf_fields(resp_payload)
    e = f.get(1)
    if isinstance(e, bytes) and e:
        ef = ic._parse_protobuf_fields(e)
        msg = ef.get(6) or ef.get(2) or ef
        if isinstance(msg, bytes):
            msg = ic._decode_string(msg) or repr(msg)
        code = ic._decode_uint32(ef.get(1, 0)) if 1 in ef else 0
        return 'code=%s %s' % (code, msg)
    return None


def is_quota_err(err):
    s = str(err or '')
    return ('超限' in s) or ('限制' in s) or ('code=540' in s)


class Session:
    def __init__(self, page):
        self.page = page
        self.resp = {}
        self.lobby = None
        self.seq = 500
        self.client_version = DEFAULT_CLIENT_VERSION
        page.on('websocket', self._on_ws)

    def _on_ws(self, ws):
        url = ws.url

        def on_f(payload):
            try:
                data = payload.encode('utf-8') if isinstance(payload, str) else bytes(payload)
                m = re.search(rb'WebGL_2022-[0-9.]+', data)
                if m:
                    self.client_version = m.group(0).decode('ascii')
                p = ic.parse_majsoul_websocket_message(data)
                if not p:
                    return
                if p.get('msg_type') == 2 and 'loginSuccess' in (p.get('method') or ''):
                    self.lobby = url
                if p.get('msg_type') == 3 and p.get('msg_index') not in self.resp:
                    self.resp[p.get('msg_index')] = p.get('data') or b''
            except Exception:
                pass

        ws.on('framereceived', on_f)
        ws.on('framesent', on_f)

    def rpc(self, method, payload, timeout=10.0):
        self.seq = (self.seq + 1) & 0xFFFF
        s = self.seq
        self.page.evaluate(
            '([h,u]) => (window.__mjWsSend ? window.__mjWsSend(h,u) : -1)',
            [build_frame(method, payload, s).hex(), [self.lobby] if self.lobby else None])
        dl = time.time() + timeout
        while time.time() < dl:
            if s in self.resp:
                return self.resp[s]
            self.page.wait_for_timeout(50)
        return None

    def list_records(self, start, count):
        payload = (ic._pb_uint_field(1, start) + ic._pb_uint_field(2, count)
                   + ic._pb_uint_field(3, 0))
        r = self.rpc('lq.Lobby.fetchGameRecordList', payload, 15)
        if r is None:
            return None
        f = ic._parse_protobuf_fields(r)
        recs = f.get(3) or []
        if isinstance(recs, bytes):
            recs = [recs]
        out = []
        for raw in recs:
            rf = ic._parse_protobuf_fields(raw)
            out.append({
                'uuid': ic._decode_string(rf.get(1, b'')),
                'start_time': int(rf.get(2, 0) or 0),
                'end_time': int(rf.get(3, 0) or 0),
            })
        return out

    def fetch_record(self, uuid, version=None):
        version = version or self.client_version or DEFAULT_CLIENT_VERSION
        payload = (ic._pb_bytes_field(1, uuid.encode('utf-8'))
                   + ic._pb_bytes_field(2, version.encode('utf-8')))
        r = self.rpc('lq.Lobby.fetchGameRecord', payload, 20)
        if r is None:
            return None, 'timeout'
        e = err_text(r)
        if e:
            return None, e
        f = ic._parse_protobuf_fields(r)
        return f.get(4) or b'', None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(ROOT, 'logs', 'paipu'))
    ap.add_argument('--wait-load', type=float, default=45.0)
    ap.add_argument('--headed', action='store_true')
    ap.add_argument('--max-records', type=int, default=2000)
    ap.add_argument('--count-per-page', type=int, default=20)
    ap.add_argument('--list-only', action='store_true')
    ap.add_argument('--sleep', type=float, default=0.8)
    ap.add_argument('--no-list', action='store_true')
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    idx_path = os.path.join(args.out, 'index.jsonl')
    done = set()
    for _fn in os.listdir(args.out):
        if _fn.endswith('.bin'):
            done.add(_fn[:-4])

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=ic.BROWSER_USER_DATA_DIR,
            headless=not args.headed,
            no_viewport=True,
            args=['--disable-blink-features=AutomationControlled',
                  '--no-first-run', '--no-default-browser-check',
                  '--no-proxy-server', '--proxy-bypass-list=*'])
        try:
            ctx.add_init_script(ic.WS_SEND_INIT_SCRIPT)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            sess = Session(page)
            page.goto(ic.MAJSOUL_WEB_URL, wait_until='domcontentloaded', timeout=60000)
            _t0 = time.time()
            while time.time() - _t0 < args.wait_load and not sess.lobby:
                page.wait_for_timeout(1000)
            print('lobby', sess.lobby, 'after %.0fs' % (time.time() - _t0), flush=True)

            all_recs = []
            if args.no_list:
                if os.path.exists(idx_path):
                    for _l in open(idx_path, encoding='utf-8'):
                        try:
                            all_recs.append(json.loads(_l))
                        except Exception:
                            pass
                print('index loaded', len(all_recs), flush=True)
            else:
                start = 0
                while start < args.max_records:
                    recs = sess.list_records(start, args.count_per_page)
                    if recs is None:
                        print('list timeout at', start, flush=True)
                        break
                    if not recs:
                        break
                    all_recs.extend(recs)
                    print('listed', start, '-', start + len(recs), flush=True)
                    start += len(recs)
                    if len(recs) < args.count_per_page:
                        break
                print('total listed', len(all_recs), flush=True)
            seen = set()
            if os.path.exists(idx_path):
                for _l in open(idx_path, encoding='utf-8'):
                    try:
                        seen.add(json.loads(_l)['uuid'])
                    except Exception:
                        pass
            added = 0
            with open(idx_path, 'a', encoding='utf-8') as f:
                for r in all_recs:
                    if r['uuid'] in seen:
                        continue
                    seen.add(r['uuid'])
                    added += 1
                    f.write(json.dumps(r, ensure_ascii=False) + '\n')
            print('index added', added, 'total known', len(seen), flush=True)

            if args.list_only:
                return 0

            fetched = 0
            fails = 0
            consec = 0
            for r in all_recs:
                u = r['uuid']
                if not u or u in done:
                    continue
                blob, err = None, None
                for attempt in range(5):
                    blob, err = sess.fetch_record(u)
                    if not err:
                        break
                    if is_quota_err(err):
                        break
                    wait = 2.0 * (attempt + 1) * (attempt + 1)
                    page.wait_for_timeout(int(wait * 1000))
                if err:
                    fails += 1
                    consec += 1
                    print('fetch fail', u, err, 'fails', fails, flush=True)
                    if is_quota_err(err):
                        print('quota reached, stop fetching', flush=True)
                        break
                    if consec >= 3:
                        print('consec fails, abort this run', flush=True)
                        break
                    continue
                consec = 0
                p = os.path.join(args.out, u + '.bin')
                with open(p, 'wb') as f:
                    f.write(blob)
                fetched += 1
                if fetched % 10 == 0:
                    print('fetched', fetched, 'fails', fails, 'last', u, 'len', len(blob), flush=True)
                if args.sleep > 0:
                    page.wait_for_timeout(int(args.sleep * 1000))
            print('fetched total', fetched, 'fails', fails, flush=True)
        finally:
            ctx.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
