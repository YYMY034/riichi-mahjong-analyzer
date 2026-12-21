# -*- coding: utf-8 -*-
"""把半庄 mjai 对局转换成「四人东风场」样本（数据增强）。

公开语料（天鳳鳳凰 / 雀魂玉・王座）全是半庄，而本项目实战是四人东。
Mortal 的引擎按 `kyoku_first` 区分东场/半庄：把半庄对局截到东4 结束、
把 `start_game.kyoku_first` 改成 4，就得到一条符合东场语义的样本
（东1-东4 的牌河/分数都是真实的；东4 在样本里当末局）。

用法：
  python -I make_east4.py --tar data/majsoul-throne-2026.tar \
      --count 300 --out data/east4
  python -I make_east4.py --validate data/east4   # 用 mortal_pipe 跑一遍
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import tarfile

import zstandard


def decompress(blob):
    return zstandard.ZstdDecompressor().decompressobj().decompress(blob)


def slice_east4(events):
    out = []
    started = False
    for ev in events:
        t = ev.get('type')
        if t == 'start_game':
            ev = dict(ev)
            ev['kyoku_first'] = 4
            out.append(ev)
            continue
        if t == 'start_kyoku':
            started = True
            bakaze = str(ev.get('bakaze') or 'E')
            if bakaze != 'E':
                break
        out.append(ev)
    if not started:
        return None
    if not out or out[-1].get('type') != 'end_game':
        out.append({'type': 'end_game'})
    return out


def from_tar(tar_path, count, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    tf = tarfile.open(tar_path)
    names = [n for n in tf.getnames() if n.endswith('.mjai.json.zst')]
    written = 0
    seen = 0
    for name in names:
        if written >= count:
            break
        seen += 1
        try:
            raw = decompress(tf.extractfile(name).read())
            events = [json.loads(x) for x in
                      raw.decode('utf-8', 'ignore').splitlines() if x.strip()]
        except Exception:
            continue
        if not events or events[0].get('type') != 'start_game':
            continue
        if events[0].get('kyoku_first') != 0:
            continue
        sliced = slice_east4(events)
        if not sliced:
            continue
        dst = os.path.join(out_dir, os.path.basename(name)[:-4])
        with open(dst, 'w', encoding='utf-8') as w:
            for ev in sliced:
                w.write(json.dumps(ev, ensure_ascii=False) + '\n')
        written += 1
    return {'tar': os.path.basename(tar_path), 'scanned': seen,
            'written': written, 'out': out_dir}


def validate(pattern):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    sys.path.insert(0, os.path.join(os.path.dirname(
        os.path.abspath(__file__)), 'lib'))
    import mortal_pipe as mp
    files = sorted(glob.glob(os.path.join(pattern, '*.mjai.json')))
    if not files:
        print('no files in', pattern)
        return 1
    eng = mp.MortalPipe()
    bad = 0
    asked = 0
    games = 0
    for fp in files:
        p = eng
        p.reset(4)
        games += 1
        events = [json.loads(x) for x in open(fp, encoding='utf-8') if x.strip()]
        for ev in events:
            if ev.get('type') == 'start_game':
                continue
            p.on_event(ev)
            if ev.get('type') == 'tsumo' and int(ev.get('actor', -1)) == 0:
                moves = p._moves()
                asked += 1
                if not moves or moves[0].get('type') not in (
                        'dahai', 'reach', 'ankan', 'kakan', 'hora', 'none'):
                    bad += 1
    print(json.dumps({'games': games, 'asks': asked, 'bad': bad}))
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tar')
    ap.add_argument('--count', type=int, default=200)
    ap.add_argument('--out', default='data/east4')
    ap.add_argument('--validate')
    args = ap.parse_args()
    if args.validate:
        return validate(args.validate)
    if not args.tar:
        ap.error('--tar or --validate required')
    print(json.dumps(from_tar(args.tar, args.count, args.out),
                     ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
