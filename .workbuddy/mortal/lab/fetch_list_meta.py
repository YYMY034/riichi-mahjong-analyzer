import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
sys.path.insert(0, ROOT)
import liqi_pb2
import paipu_probe as pp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--days', type=int, default=10)
    ap.add_argument('--out', default=os.path.join(ROOT, 'logs', 'paipu', 'list_meta.jsonl'))
    ap.add_argument('--count', type=int, default=100)
    ap.add_argument('--wait-login', type=float, default=60.0)
    args = ap.parse_args()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            pp.PROFILE, headless=True, no_viewport=True,
            args=['--disable-blink-features=AutomationControlled',
                  '--no-first-run', '--no-default-browser-check',
                  '--no-proxy-server', '--proxy-bypass-list=*'])
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            probe = pp.Probe()
            probe._page = page
            ctx.add_init_script(pp.mi.WS_SEND_INIT_SCRIPT)
            page.on('websocket', probe.on_ws)
            page.goto(pp.WEB_URL, wait_until='domcontentloaded', timeout=60000)
            if not probe.wait_login(args.wait_login):
                print('login fail', flush=True)
                return 2
            page.wait_for_timeout(1500)
            req = liqi_pb2.ReqGameRecordListV2()
            req.tag = 0
            now = int(time.time())
            req.begin_time = now - args.days * 86400
            req.end_time = now
            raw = probe.send('lq.Lobby.fetchGameRecordListV2', req.SerializeToString())
            if not raw:
                print('list v2 no resp', flush=True)
                return 3
            resp = liqi_pb2.ResGameRecordListV2()
            resp.ParseFromString(raw)
            print('list error', resp.error.code, resp.error.message,
                  'range', resp.actual_begin_time, resp.actual_end_time, flush=True)
            if resp.error.code:
                return 3
            it = resp.iterator
            out = []
            while it:
                r2 = liqi_pb2.ReqNextGameRecordList()
                r2.iterator = it
                r2.count = args.count
                raw2 = probe.send('lq.Lobby.fetchNextGameRecordList', r2.SerializeToString())
                if not raw2:
                    print('next no resp', flush=True)
                    break
                resp2 = liqi_pb2.ResNextGameRecordList()
                resp2.ParseFromString(raw2)
                if resp2.error.code:
                    print('next error', resp2.error.code, resp2.error.message, flush=True)
                    break
                if not resp2.entries:
                    break
                for e in resp2.entries:
                    out.append({
                        'uuid': e.uuid,
                        'start_time': e.start_time,
                        'end_time': e.end_time,
                        'tag': e.tag,
                        'subtag': e.subtag,
                        'standard_rule': e.standard_rule,
                        'players': [{
                            'account_id': pl.account_id,
                            'seat': pl.seat,
                            'nickname': pl.nickname,
                            'rank': pl.rank,
                            'pt': pl.pt,
                            'point': pl.point,
                        } for pl in e.players],
                    })
                print('batch', len(resp2.entries), 'total', len(out), flush=True)
                it = resp2.next
            with open(args.out, 'w', encoding='utf-8') as f:
                for r in out:
                    f.write(json.dumps(r, ensure_ascii=False) + '\n')
            print('saved', args.out, len(out), flush=True)
            return 0
        finally:
            ctx.close()


if __name__ == '__main__':
    sys.exit(main())
