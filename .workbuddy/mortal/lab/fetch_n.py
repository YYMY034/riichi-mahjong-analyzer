import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_records as fr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=200)
    ap.add_argument('--out', default=os.path.join(fr.ROOT, 'logs', 'paipu'))
    ap.add_argument('--wait-load', type=float, default=120.0)
    ap.add_argument('--sleep', type=float, default=0.8)
    ap.add_argument('--queue', default='')
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    index = os.path.join(args.out, 'index.jsonl')
    rows = []
    if os.path.exists(index):
        for line in open(index, encoding='utf-8'):
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    done = set(f[:-4] for f in os.listdir(args.out) if f.endswith('.bin'))
    if args.queue and os.path.exists(args.queue):
        queue = [l.strip() for l in open(args.queue, encoding='utf-8') if l.strip()]
        todo = [u for u in queue if u not in done][:int(args.limit)]
        print('queue total', len(queue), 'this run', len(todo), flush=True)
    else:
        todo = [r['uuid'] for r in rows if r.get('uuid') and r['uuid'] not in done]
        todo = todo[:int(args.limit)]
        print('missing total', len([r for r in rows if r.get('uuid') and r['uuid'] not in done]),
              'this run', len(todo), flush=True)
    if not todo:
        return 0
    from playwright.sync_api import sync_playwright
    fetched = 0
    fails = 0
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=fr.ic.BROWSER_USER_DATA_DIR,
            headless=True,
            no_viewport=True,
            args=['--disable-blink-features=AutomationControlled',
                  '--no-first-run', '--no-default-browser-check',
                  '--no-proxy-server', '--proxy-bypass-list=*'])
        try:
            ctx.add_init_script(fr.ic.WS_SEND_INIT_SCRIPT)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            sess = fr.Session(page)
            page.goto(fr.ic.MAJSOUL_WEB_URL, wait_until='domcontentloaded', timeout=60000)
            t0 = time.time()
            while time.time() - t0 < args.wait_load and not sess.lobby:
                page.wait_for_timeout(1000)
            print('lobby', sess.lobby, 'after %.0fs' % (time.time() - t0), flush=True)
            if not sess.lobby:
                print('lobby not detected, try rpc anyway', flush=True)
            for i, u in enumerate(todo, 1):
                blob, err = None, None
                for attempt in range(5):
                    blob, err = sess.fetch_record(u)
                    if not err:
                        break
                    if fr.is_quota_err(err):
                        break
                    page.wait_for_timeout(int(2.0 * (attempt + 1) * (attempt + 1) * 1000))
                if err:
                    fails += 1
                    print('fetch fail', i, u, err, 'fails', fails, flush=True)
                    if fr.is_quota_err(err):
                        print('quota reached, stop', flush=True)
                        break
                    if fails >= 3:
                        print('consec fails, abort', flush=True)
                        break
                    continue
                fails = 0
                p = os.path.join(args.out, u + '.bin')
                with open(p, 'wb') as f:
                    f.write(blob)
                fetched += 1
                if fetched % 10 == 0 or fetched == 1:
                    print('fetched', fetched, '/', len(todo), 'last', u, 'len', len(blob), flush=True)
                if args.sleep > 0:
                    page.wait_for_timeout(int(args.sleep * 1000))
            print('done fetched', fetched, 'fails', fails, flush=True)
        finally:
            ctx.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
