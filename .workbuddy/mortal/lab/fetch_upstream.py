#!/usr/bin/env python3
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE_API = 'https://data.jsdelivr.com/v1/packages/gh/Equim-chan/Mortal@main?structure=flat'
BASE_RAW = 'https://cdn.jsdelivr.net/gh/Equim-chan/Mortal@main'
SKIP_PREFIX = ('/docs/', '/log-viewer/', '/.github/', '/assets/')


def fetch(url, binary=True, retries=4):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'curl/8'})
            with urllib.request.urlopen(req, timeout=90) as r:
                data = r.read()
            return data
        except Exception as e:
            last = e
            time.sleep(1.5 * (i + 1))
    raise last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    ap.add_argument('--list-only', action='store_true')
    args = ap.parse_args()

    tree = json.loads(fetch(BASE_API))
    names = [f['name'] for f in tree['files']]
    keep = [n for n in names
            if not n.startswith(SKIP_PREFIX) and not n.endswith('/')]
    if args.list_only:
        print('\n'.join(keep))
        return 0

    os.makedirs(args.out, exist_ok=True)
    total = 0
    for name in keep:
        rel = name.lstrip('/')
        dst = os.path.join(args.out, rel.replace('/', os.sep))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            continue
        data = fetch(BASE_RAW + name)
        with open(dst, 'wb') as f:
            f.write(data)
        total += len(data)
        sys.stderr.write('%-60s %8d\n' % (rel, len(data)))
        sys.stderr.flush()
    sys.stderr.write('total bytes %d in %d files\n' % (total, len(keep)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
