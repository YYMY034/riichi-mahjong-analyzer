import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fetch_records as fr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('uuid')
    ap.add_argument('--out', default=os.path.join(fr.ROOT, 'logs', 'paipu'))
    ap.add_argument('--wait-load', type=float, default=120.0)
    ap.add_argument('--attempts', type=int, default=20)
    ap.add_argument('--gap', type=float, default=8.0)
    args = ap.parse_args()
    out = os.path.join(args.out, args.uuid + '.bin')
    if os.path.isfile(out) and os.path.getsize(out) > 0:
        print('already', out, flush=True)
        return 0
    from playwright.sync_api import sync_playwright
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
            for k in range(args.attempts):
                blob, err = sess.fetch_record(args.uuid)
                print('attempt', k + 1, 'err', err,
                      'len', len(blob) if blob else 0, flush=True)
                if blob:
                    with open(out, 'wb') as f:
                        f.write(blob)
                    print('saved', out, len(blob), flush=True)
                    return 0
                if err and fr.is_quota_err(err):
                    print('quota reached', flush=True)
                    return 2
                page.wait_for_timeout(int(args.gap * 1000))
            return 1
        finally:
            ctx.close()


if __name__ == '__main__':
    sys.exit(main())
