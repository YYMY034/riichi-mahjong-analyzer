# -*- coding: utf-8 -*-
"""r57.64 断言：mjson 的 `start_kyoku.scores` 必须是**真实点数**。

★背景★ `.workbuddy/tools/replay_to_mjai.py` 旧版把 scores 写死成
    `[25000] * self.n`（占位）。后果：
      · 444 个 mjson 的 scores **全部**是 25000（`audit_score_ledger.py` 记录）
      · 所有"点数额"复盘只能退回 `replay_*_game_end.json` 反解座位，
        样本 294 局而不是 444 局，且要自己猜座位对齐
    r57.64 改为从同一个 game_end 文件的 `score_history`（tag='new_round'）
    取每局真实点数，用 **honba 相等** 作为对齐校验，对不上就退回占位
    （宁可占位，不可写错）。

★为什么断言要这么写★
  ① 只断言"字段存在"是没用的 —— 字段一直都在，值是错的。
     必须断言 `!= [25000]*4` 且**等于 score_history 里的那个数组**。
  ② 对齐校验必须能被单独验证：造一条 honba 不匹配的记录，
     要求该局退回 None，而不是悄悄取到邻局的点数。
  ③ 长度保护必须验证：scores 长度 != 人数时退回占位
     （akochan 用 scores 长度判人数，写错长度比写错值更危险）。

用法：python probe_r5764_kyoku_scores.py
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding='utf-8')

import replay_to_mjai as R          # noqa: E402

fails = []
oks = []


def ck(name, cond, extra=''):
    if cond:
        oks.append(name)
        print('  PASS  %s%s' % (name, ('  [%s]' % extra) if extra else ''))
    else:
        fails.append(name)
        print('  FAIL  %s%s' % (name, ('  [%s]' % extra) if extra else ''))


def _pick_multi_round_file():
    """找一份**多局**的 game_end 文件（多局才有非 25000 的点数可验）。"""
    best = None
    for f in sorted(glob.glob(os.path.join(R.LOGS, 'replay_*_game_end.json'))):
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        nr = [x for x in (d.get('score_history') or [])
              if isinstance(x, dict) and x.get('tag') == 'new_round']
        if len(nr) >= 3:
            best = (f, d, nr)
            if len(nr) >= 8:
                break
    return best


def main():
    print('源: %s' % R.__file__)

    # ── A. 数据类本身 ─────────────────────────────────────────
    s = R.GameSpec(4, 0, 'E', 0, 0, None, 1, scores=[1, 2, 3, 4])
    ck('A1 GameSpec 收下 scores', s.scores == [1, 2, 3, 4], str(s.scores))
    s2 = R.GameSpec(4, 0, 'E', 0, 0, None, 1)
    ck('A2 不给 scores ⇒ None（不是 [] 也不是 25000）', s2.scores is None,
       repr(s2.scores))

    # ── B. 真文件上的对齐 ─────────────────────────────────────
    got = _pick_multi_round_file()
    if not got:
        ck('B0 找到多局 game_end 文件', False)
        print('\n汇总: %d PASS / %d FAIL' % (len(oks), len(fails)))
        return 1 if fails else 0
    path, d, nr = got
    print('  样本文件: %s（%d 局）' % (os.path.basename(path), len(nr)))
    specs = R.scan_replay(path)
    ck('B1 spec 数与 new_round 数一致', len(specs) == len(nr),
       '%d vs %d' % (len(specs), len(nr)))

    same = sum(1 for sp, x in zip(specs, nr)
               if sp.scores and list(sp.scores) == list(x['scores']))
    ck('B2 每一局 scores 都与 score_history 完全相等',
       same == min(len(specs), len(nr)), '%d/%d' % (same, len(nr)))

    non25 = [sp for sp in specs if sp.scores and sp.scores != [25000] * 4]
    ck('B3 多局文件里存在非 25000 的真实点数', len(non25) >= 1,
       '%d 局带真实点数' % len(non25))

    # honba 独立校验：scores 和 honba 来自**同一份** score_history，
    # 若顺序错位，honba 会先露馅
    hon_ok = sum(1 for sp, x in zip(specs, nr)
                 if int(sp.honba) == int(x.get('honba', -99)))
    ck('B4 honba 逐局对齐（对齐依据不是"顺序假设"）',
       hon_ok == min(len(specs), len(nr)), '%d/%d' % (hon_ok, len(nr)))

    # ── C. 产物层：start_kyoku.scores ─────────────────────────
    # pick_seat 返回 (score, seat, game) 三元组
    _sc0, seat, g = R.pick_seat(specs[0])
    st = next(e for e in g.events if e['type'] == 'start_kyoku')
    ck('C1 首局 start_kyoku.scores 是 25000 占位（首局本来就该是）',
       st['scores'] == [25000] * 4, str(st['scores']))

    if len(specs) > 1:
        _sc1, seat1, g2 = R.pick_seat(specs[1])
        st2 = next(e for e in g2.events if e['type'] == 'start_kyoku')
        ck('C2 第 2 局 start_kyoku.scores 等于 score_history 的真实值',
           st2['scores'] == list(nr[1]['scores']),
           '%s vs %s' % (st2['scores'], nr[1]['scores']))
        ck('C3 且**不是** 25000 占位（这条才是本轮修的 bug）',
           st2['scores'] != [25000] * 4, str(st2['scores']))

    # ── D. 错位保护 ───────────────────────────────────────────
    sp = R.GameSpec(4, 0, 'E', 7, 0, None, 1, scores=[25000] * 4)
    sp.scores = None
    d_fake = {'events': [], 'score_history': [{'tag': 'new_round', 'honba': 0,
                                               'scores': [9, 9, 9, 9]}]}
    # 直接调 scan_replay 的等价逻辑：造一份 honba 不匹配的 mini 文件
    import tempfile
    tmp = os.path.join(HERE, '_tmp_kyoku_probe.json')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump({'events': [{'details': {'message':
                    '对局初始化: 4人麻将 庄家=0 场风=东 本场=5 供托=0 '
                    '我的座位=待定'}}],
                   'score_history': [{'tag': 'new_round', 'honba': 0,
                                      'scores': [9, 9, 9, 9]}]}, f,
                  ensure_ascii=False)
    try:
        specs_f = R.scan_replay(tmp)
        ck('D1 honba 全不匹配（本场=5 vs 记录=0）⇒ 该局 scores 退回 None',
           bool(specs_f) and specs_f[0].scores is None,
           repr(specs_f[0].scores) if specs_f else 'no spec')
        ck('D2 且留下 note（可追溯）',
           bool(specs_f) and any('score_history 未对上' in n
                                 for n in specs_f[0].notes))
    finally:
        pass  # ★不删★ 本环境有安全删除闸门，累计删满 50 个会把整轮回归打死

    # D3/D4 偏移容忍：score_history 多一条（session 从半局开始）
    tmp2 = os.path.join(HERE, '_tmp_kyoku_probe2.json')
    with open(tmp2, 'w', encoding='utf-8') as f:
        json.dump({'events': [{'details': {'message':
                    '对局初始化: 4人麻将 庄家=0 场风=东 本场=0 供托=0 '
                    '我的座位=待定'}}],
                   'score_history': [{'tag': 'new_round', 'honba': 1,
                                      'scores': [1, 1, 1, 1]},
                                     {'tag': 'new_round', 'honba': 0,
                                      'scores': [25000, 26000, 25000, 24000]}]},
                  f, ensure_ascii=False)
    try:
        sp2 = R.scan_replay(tmp2)
        ck('D3 多出一条 honba=1 ⇒ 本局仍能取到 honba=0 那条（±1 窗口）',
           bool(sp2) and sp2[0].scores == [25000, 26000, 25000, 24000],
           repr(sp2[0].scores) if sp2 else 'no spec')
        ck('D4 且取的是 honba=0 那条，不是 honba=1 那条',
           bool(sp2) and sp2[0].scores != [1, 1, 1, 1])
    finally:
        pass  # ★不删★ 同上

    # ── E. 长度保护 ───────────────────────────────────────────
    sp3 = R.GameSpec(4, 0, 'E', 0, 0, None, 1, scores=[1, 2, 3])
    g3 = R.build_game(sp3, 0)
    st3 = next(e for e in g3.events if e['type'] == 'start_kyoku')
    ck('E1 scores 长度≠人数 ⇒ 退回 [25000]*4（长度比数值更危险）',
       st3['scores'] == [25000] * 4, str(st3['scores']))

    print('\n汇总: %d PASS / %d FAIL' % (len(oks), len(fails)))
    if fails:
        print('FAILED:', fails)
    return 0 if not fails else 1


if __name__ == '__main__':
    sys.exit(main())
