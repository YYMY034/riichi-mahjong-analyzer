# -*- coding: utf-8 -*-
"""Bug-1 补丁：start_kyoku.kyoku 从「会话内全局局号」改为「巡内局号 1-4」。

背景（任务规格 §1）：replay_to_mjai.py 曾把 GameSpec 的 kyoku 填成
len(specs)+1（会话内全局局号）。akochan selector.cpp 算
kyoku_mod = kyoku_first + bakaze*4 + kyoku - 1 后断言 oyaid - kyoku_mod + 12 >= 0，
全局局号 >9 必炸 —— 219/405 局启动即崩的根因。

修法：不重转 mjson，按会话内局序从 meta.json 的 dealer_no（绝对庄家）/ bakaze /
honba 推导巡内局号，回写 mjson 的 start_kyoku.kyoku 与 meta.json 的 kyoku。

推导规则（任务规格 §1）：
  1. 新 match 起点（任一）：会话首局；场风倒退（南→东、西→南）；
     庄家回跳到本 match 起始庄且 honba=0
  2. 场风前进（东→南）= 同一 match 进下一轮，kyoku 重置 1
  3. honba>0 = 上一局的重复（连庄），kyoku 与上局相同
  4. 同场风 honba=0 正常轮转 = kyoku+1；轮转会超出 4 或庄家异常跳变 ⇒ 新 match

验证基线（会话 20261021_12005 共 29 局，任务规格人工核对表）：
  g01-g04=E1-4  g05=E1(新 match)  g07-g09=3,3,3(连庄)  g10=E4
  g25=S1(东→南)  g26=E1(南→东，新 match)

用法：
  python .workbuddy/tools/patch_kyoku.py --check     # 只推导打印，不写
  python .workbuddy/tools/patch_kyoku.py --apply     # 回写 mjson + meta.json
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MJAI_DIR = os.path.join(ROOT, 'logs', 'mjai')

BAKAZE_ORDER = ['E', 'S', 'W', 'N']
NAME_RE = re.compile(r'^mjai_(.+)_g(\d+)\.mjson$')


def derive_kyoku(seq):
    """seq: 按会话内局序的 [(bakaze, dealer, honba), ...]。
    返回 (kyoku 列表, warnings 列表, kinds 列表)。"""
    out, warns, kinds = [], [], []
    match_start_dealer = None
    prev = None
    for i, (bakaze, dealer, honba) in enumerate(seq):
        tag = 'g%02d' % (i + 1)
        w = None
        if prev is None:
            kind = 'new_match'                       # 规则 1：会话首局
        elif bakaze != prev['bakaze']:
            step = (BAKAZE_ORDER.index(bakaze)
                    - BAKAZE_ORDER.index(prev['bakaze'])) % 4
            if step == 1:
                kind = 'next_round'                  # 规则 2：场风前进
            else:
                kind = 'new_match'                   # 规则 1：场风倒退
                if honba > 0:
                    w = '%s 场风倒退但 honba=%d>0，按新 match 处理' % (tag, honba)
        elif honba > 0:
            kind = 'renchan'                         # 规则 3：连庄重复
            if dealer != prev['dealer']:
                w = '%s honba=%d>0 但庄家 %d != 上局庄家 %d' % (
                    tag, honba, dealer, prev['dealer'])
        elif dealer == match_start_dealer and dealer != prev['dealer']:
            kind = 'new_match'                       # 规则 1：庄家回跳到起始庄
        elif dealer == (prev['dealer'] + 1) % 4 and prev['kyoku'] < 4:
            kind = 'next_kyoku'                      # 规则 4：正常轮转
        else:
            kind = 'new_match'                       # 规则 4：轮转超 4/异常跳变
            if (dealer == (prev['dealer'] + 1) % 4):
                w = '%s 同场风轮转但上局已是巡内第 %d 局 ⇒ 判新 match' % (
                    tag, prev['kyoku'])
            else:
                w = '%s 同场风庄家 %d→%d 跳变且 honba=0 ⇒ 判新 match' % (
                    tag, prev['dealer'], dealer)

        if kind == 'new_match':
            match_start_dealer = dealer
            kyoku = 1
        elif kind == 'next_round':
            kyoku = 1
            if dealer != match_start_dealer:
                w = '%s 场风前进但庄家 %d != match 起始庄 %d' % (
                    tag, dealer, match_start_dealer)
        elif kind == 'renchan':
            kyoku = prev['kyoku']
        else:
            kyoku = prev['kyoku'] + 1

        out.append(kyoku)
        kinds.append(kind)
        if w:
            warns.append(w)
        prev = {'bakaze': bakaze, 'dealer': dealer, 'kyoku': kyoku}
    return out, warns, kinds


def load_sessions():
    """按会话(stamp)分组，组内按局号排序。
    返回 {stamp: [(gno, mjson_path, meta_path, bakaze, dealer, honba), ...]}"""
    sessions = {}
    for fp in sorted(glob.glob(os.path.join(MJAI_DIR, '*.mjson'))):
        m = NAME_RE.match(os.path.basename(fp))
        if not m:
            print('[skip] 文件名不匹配: %s' % os.path.basename(fp))
            continue
        stamp, gno = m.group(1), int(m.group(2))
        meta_fp = fp[:-6] + '.meta.json'
        try:
            with open(meta_fp, encoding='utf-8') as f:
                meta = json.load(f)
        except Exception as e:
            print('[skip] meta 读取失败 %s: %s' % (meta_fp, e))
            continue
        bakaze = meta.get('bakaze')
        dealer = meta.get('dealer_no')
        honba = meta.get('honba')
        if bakaze not in BAKAZE_ORDER or not isinstance(dealer, int) \
                or not isinstance(honba, int):
            print('[skip] meta 字段缺失 %s: bakaze=%r dealer=%r honba=%r'
                  % (os.path.basename(fp), bakaze, dealer, honba))
            continue
        sessions.setdefault(stamp, []).append(
            (gno, fp, meta_fp, bakaze, dealer, honba))
    for stamp in sessions:
        sessions[stamp].sort(key=lambda x: x[0])
    return sessions


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='回写 mjson/meta')
    ap.add_argument('--check', action='store_true', help='只推导打印')
    args = ap.parse_args()
    if not (args.apply or args.check):
        args.check = True

    sessions = load_sessions()
    n_games = sum(len(v) for v in sessions.values())
    print('会话数=%d 总局数=%d' % (len(sessions), n_games))

    out_of_range = []
    all_warns = []
    kind_stat = {}
    for stamp in sorted(sessions):
        games = sessions[stamp]
        seq = [(b, d, h) for _, _, _, b, d, h in games]
        kyokus, warns, kinds = derive_kyoku(seq)
        for (gno, fp, meta_fp, _, _, _), ky, kind in zip(games, kyokus, kinds):
            kind_stat[kind] = kind_stat.get(kind, 0) + 1
            mark = '' if 1 <= ky <= 4 else '  <<< 越界!'
            if mark:
                out_of_range.append((stamp, gno, ky))
            if args.check:
                print('  %s g%02d -> kyoku=%d (%s)%s'
                      % (stamp, gno, ky, kind, mark))
        for w in warns:
            all_warns.append('%s: %s' % (stamp, w))

    print('\n判定分布: %s' % kind_stat)
    print('越界局数: %d' % len(out_of_range))
    print('警告条数: %d' % len(all_warns))
    for w in all_warns[:30]:
        print('  ~ %s' % w)

    if not args.apply:
        print('\n(--check 模式，未写盘。加 --apply 回写)')
        return 0 if not out_of_range else 1

    n_patched = 0
    for stamp in sorted(sessions):
        games = sessions[stamp]
        seq = [(b, d, h) for _, _, _, b, d, h in games]
        kyokus, _, _ = derive_kyoku(seq)
        for (gno, fp, meta_fp, _, _, _), ky in zip(games, kyokus):
            # mjson：只改首条 start_kyoku 的 kyoku 字段
            with open(fp, encoding='utf-8') as f:
                lines = f.readlines()
            hit = 0
            for li, line in enumerate(lines):
                line_s = line.strip()
                if not line_s:
                    continue
                ev = json.loads(line_s)
                if ev.get('type') == 'start_kyoku':
                    if ev.get('kyoku') != ky:
                        ev['kyoku'] = ky
                        lines[li] = json.dumps(ev, ensure_ascii=False) + '\n'
                        hit += 1
                    break
            if hit:
                with open(fp, 'w', encoding='utf-8') as f:
                    f.writelines(lines)
                n_patched += 1
            # meta.json 同步
            with open(meta_fp, encoding='utf-8') as f:
                meta = json.load(f)
            if meta.get('kyoku') != ky:
                meta['kyoku'] = ky
                with open(meta_fp, 'w', encoding='utf-8') as f:
                    json.dump(meta, f, ensure_ascii=False, indent=1)

    print('\n已回写 %d 个 mjson（%d 个需要改 kyoku）' % (n_games, n_patched))
    return 0


if __name__ == '__main__':
    sys.exit(main())
