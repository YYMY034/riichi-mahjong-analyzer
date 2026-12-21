# -*- coding: utf-8 -*-
"""扫描 mjai tar 数据集，统计房间/东风场，并按需抽取四人东对局。

数据来源（HF 镜像）：
  nikketryhard/tenhou-houou-mjai
    majsoul-jade-YYYY.tar / majsoul-throne-YYYY.tar  （雀魂玉之间 / 王座之间）
    tenhou-houou-YYYY.tar                            （天鳳鳳凰）
  每个对局是 <id>.mjai.json.zst，首行 start_game 带 kyoku_first
  （0=半庄 四人南，4=四人东风场）。

用法：
  python -I .workbuddy/mortal/data_scan.py --tar data/majsoul-throne-2026.tar
  python -I .workbuddy/mortal/data_scan.py --tar ... --extract-east 3000 \
      --out data/east4
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tarfile

import zstandard

PREFIX = 8192


def first_line(tf, name):
    try:
        f = tf.extractfile(name)
        if f is None:
            return None
        blob = f.read(PREFIX)
        if not blob:
            return None
        d = zstandard.ZstdDecompressor().decompressobj()
        txt = d.decompress(blob).decode('utf-8', 'ignore')
    except Exception:
        return None
    for line in txt.splitlines():
        line = line.strip()
        if line:
            try:
                return json.loads(line)
            except Exception:
                return None
    return None


def full_game(tf, name):
    blob = tf.extractfile(name).read()
    d = zstandard.ZstdDecompressor().decompressobj()
    return d.decompress(blob)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tar', required=True)
    ap.add_argument('--extract-east', type=int, default=0)
    ap.add_argument('--out', default='')
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()
    tf = tarfile.open(args.tar)
    names = [n for n in tf.getnames() if n.endswith('.mjai.json.zst')]
    if args.limit:
        names = names[:args.limit]
    n = east = south = other = bad = 0
    written = 0
    if args.extract_east and args.out:
        os.makedirs(args.out, exist_ok=True)
    for name in names:
        ev = first_line(tf, name)
        if not ev or ev.get('type') != 'start_game':
            bad += 1
            continue
        n += 1
        kf = ev.get('kyoku_first')
        if kf == 4:
            east += 1
        elif kf == 0:
            south += 1
        else:
            other += 1
        if kf == 4 and written < args.extract_east:
            try:
                raw = full_game(tf, name)
                dst = os.path.join(args.out,
                                   os.path.basename(name)[:-4])
                with open(dst, 'wb') as w:
                    w.write(raw)
                written += 1
            except Exception:
                pass
    print(json.dumps({'tar': os.path.basename(args.tar), 'games': n,
                      'east4': east, 'hanchan': south, 'other': other,
                      'bad': bad, 'written': written}, ensure_ascii=False))


if __name__ == '__main__':
    main()
