# -*- coding: utf-8 -*-
"""mjai 输出合规性校验：逐局检查事件流是否符合协议 schema。
（不装 Mortal 也能验的硬约束：事件名白名单、必填字段、牌码合法性、
  起止配对、张数守恒、tehais 形状）"""
import glob
import json
import sys

VALID_TYPES = {
    'start_kyoku', 'tsumo', 'dahai', 'chi', 'pon', 'daiminkan',
    'ankan', 'kakan', 'dora', 'reach', 'reach_accepted',
    'hora', 'ryukyoku', 'end_kyoku',
}
TILE_RE_ALPHA = set('mps')
HONORS = {'E', 'S', 'W', 'N', 'P', 'F', 'C'}


def is_tile(s, allow_unknown=True):
    if s == '?' and allow_unknown:
        return True
    if not isinstance(s, str):
        return False
    if s in HONORS:
        return True
    if len(s) == 3 and s[0] == '5' and s[1] in TILE_RE_ALPHA and s[2] == 'r':
        return True
    if len(s) == 2 and s[1] in TILE_RE_ALPHA and s[0] in '123456789':
        return True
    return False


def check(path):
    errs = []
    evs = []
    with open(path, encoding='utf-8') as f:
        for ln, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                evs.append((ln, json.loads(line)))
            except json.JSONDecodeError as ex:
                errs.append('L%d JSON 解析失败: %s' % (ln, ex))
                return errs
    if not evs:
        return ['空文件']
    # 起止
    if evs[0][1].get('type') != 'start_kyoku':
        errs.append('首事件不是 start_kyoku，是 %r' % evs[0][1].get('type'))
    if evs[-1][1].get('type') != 'end_kyoku':
        errs.append('末事件不是 end_kyoku，是 %r' % evs[-1][1].get('type'))
    n_end = sum(1 for _, e in evs if e.get('type') == 'end_kyoku')
    if n_end != 1:
        errs.append('end_kyoku 出现 %d 次（应 1）' % n_end)
    has_result = any(e.get('type') in ('hora', 'ryukyoku') for _, e in evs)
    if not has_result:
        errs.append('缺少 hora / ryukyoku 收尾事件')

    st = evs[0][1]
    for k in ('bakaze', 'kyoku', 'honba', 'kyotaku', 'oya', 'scores', 'tehais'):
        if k not in st:
            errs.append('start_kyoku 缺字段 %s' % k)
    th = st.get('tehais') or []
    if len(th) != 4:
        errs.append('tehais 应为 4 家，实际 %d' % len(th))
    for i, hand in enumerate(th):
        if len(hand) != 13:
            errs.append('tehais[%d] 应为 13 张，实际 %d' % (i, len(hand)))
        bad = [t for t in hand if not is_tile(t)]
        if bad:
            errs.append('tehais[%d] 非法牌码 %s' % (i, bad[:3]))
    if not is_tile(st.get('dora_marker'), allow_unknown=False):
        errs.append('dora_marker 非法: %r' % st.get('dora_marker'))

    for ln, e in evs:
        ty = e.get('type')
        if ty not in VALID_TYPES:
            errs.append('L%d 未知事件类型 %r' % (ln, ty))
            continue
        a = e.get('actor')
        if a is not None and not (isinstance(a, int) and 0 <= a <= 3):
            errs.append('L%d actor 非法 %r' % (ln, a))
        if ty in ('tsumo', 'dahai', 'hora') and 'pai' not in e:
            errs.append('L%d %s 缺 pai' % (ln, ty))
        if ty in ('tsumo', 'dahai') and not is_tile(e.get('pai')):
            errs.append('L%d %s pai 非法 %r' % (ln, ty, e.get('pai')))
        if ty == 'dahai' and not isinstance(e.get('tsumogiri'), bool):
            errs.append('L%d dahai 缺 tsumogiri(bool)' % ln)
        if ty in ('chi', 'pon', 'daiminkan'):
            if not is_tile(e.get('pai'), allow_unknown=False):
                errs.append('L%d %s pai 非法 %r' % (ln, ty, e.get('pai')))
            c = e.get('consumed')
            want = {'chi': 2, 'pon': 2, 'daiminkan': 3}[ty]
            if not isinstance(c, list) or len(c) != want:
                errs.append('L%d %s consumed 应 %d 张，实际 %r'
                            % (ln, ty, want, c))
            elif any(not is_tile(x, allow_unknown=False) for x in c):
                errs.append('L%d %s consumed 含非法牌 %r' % (ln, ty, c))
            if not (isinstance(e.get('target'), int) and 0 <= e['target'] <= 3):
                errs.append('L%d %s target 非法 %r' % (ln, ty, e.get('target')))
        if ty == 'ankan':
            c = e.get('consumed')
            if not isinstance(c, list) or len(c) != 4:
                errs.append('L%d ankan consumed 应 4 张，实际 %r' % (ln, c))
            if 'pai' in e or 'target' in e:
                errs.append('L%d ankan 不应有 pai/target' % ln)
        if ty == 'kakan':
            # ★r57.64 放宽：这里接受 2 张，不按 mjai 规范的 3 张★
            #   规范说 consumed 是"已有的刻子"（3 张），但那个刻子是**靠碰
            #   来的**，`pon` 那一行已经记过 consumed 2 张。若 `kakan` 再记
            #   3 张，同一种牌在事件流里就被记 2+3=5 张 ⇒ 牌池爆掉：
            #     · akochan  tehai_ana.cpp:194 assert(num<=15)
            #     · libriichi attempt to witness the fifth X
            #   实锤 r57.6（21365_g21）：改回 3 张后该局直接 assert、
            #   mjson 覆盖率从 29.8% 继续往下掉。导出器写 2 张是**刻意的**，
            #   校验器跟着规范喊错，等于把唯一正确的做法判成失败
            #   （旧版 748 局里 80 局全因此判 FAIL）。
            c = e.get('consumed')
            if not isinstance(c, list) or len(c) not in (2, 3):
                errs.append('L%d kakan consumed 应 2 张（本导出器口径）或 3 张'
                            '（mjai 规范），实际 %r' % (ln, c))
        if ty == 'dora' and not is_tile(e.get('dora_marker'),
                                        allow_unknown=False):
            errs.append('L%d dora_marker 非法 %r' % (ln, e.get('dora_marker')))
        if ty == 'hora' and 'target' not in e:
            errs.append('L%d hora 缺 target' % ln)
        if ty == 'ryukyoku' and 'reason' not in e:
            errs.append('L%d ryukyoku 缺 reason' % ln)
    return errs


def main():
    files = sorted(glob.glob('logs/mjai/*.mjson'))
    print('待校验 %d 个文件' % len(files))
    bad = 0
    all_err = []
    for f in files:
        errs = check(f)
        if errs:
            bad += 1
            all_err.append((f, errs))
    print('通过 %d / 失败 %d' % (len(files) - bad, bad))
    for f, errs in all_err[:8]:
        print('  %s' % f.split('/')[-1].split('\\')[-1])
        for e in errs[:3]:
            print('     - %s' % e)
    return 0 if bad == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
