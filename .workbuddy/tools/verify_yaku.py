# -*- coding: utf-8 -*-
"""YakuAnalyzer 口径验证台 —— 全面仿真的地基。

为什么要先做这个：
  bb_sim v2 要仿真「役种 / 吃碰杠 / 宝牌 / 点数 / 番数」，而番数、符数、
  打点三件事**全部由项目自带的 YakuAnalyzer 算**。如果它本身口径就不对，
  仿真跑出来的「平均番数」「期望点数」都是假的，而且会比"没跑"更误导人。

  所以这里用一批**答案已知**的手牌逐条对账，期望值一律按雀魂段位场
  （= 天凤规则）填，不按"我觉得"填。

用法：
  <系统Python3.14> verify_yaku.py
  <系统Python3.14> verify_yaku.py -v      # 打印每条的役种明细
"""
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, 'mahjong_analyzer_complete.py')
sys.path.insert(0, ROOT)
os.environ['ZSMJ_NO_LOCK'] = '1'
sys.stdout.reconfigure(encoding='utf-8')

spec = importlib.util.spec_from_file_location('ya_mod', SRC)
mod = importlib.util.module_from_spec(spec)
sys.modules['ya_mod'] = mod
spec.loader.exec_module(mod)

T = mod.MahjongTile
YA = mod.YakuAnalyzer

SUIT = {'m': 'man', 'p': 'pin', 's': 'sou'}
HONOR = {'东': 1, '南': 2, '西': 3, '北': 4, '白': 5, '发': 6, '中': 7}


def h(s):
    """解析手牌：'234m 456p 白白' → [MahjongTile, ...]"""
    out = []
    for tok in s.replace('　', ' ').split():
        if tok[-1] in SUIT:
            suit = SUIT[tok[-1]]
            for ch in tok[:-1]:
                if ch.isdigit():
                    out.append(T(suit, int(ch)))
                elif ch in HONOR:
                    out.append(T('honor', HONOR[ch]))
                else:
                    raise ValueError('无法解析 %r 里的 %r' % (tok, ch))
        else:
            for ch in tok:
                if ch not in HONOR:
                    raise ValueError('无法解析 %r' % tok)
                out.append(T('honor', HONOR[ch]))
    return out


def pon(s):
    return {'type': 'pon', 'tiles': h(s)}


def chi(s):
    return {'type': 'chi', 'tiles': h(s)}


def minkan(s):
    return {'type': 'kan', 'tiles': h(s), 'is_ankan': False}


def ankan(s):
    return {'type': 'kan', 'tiles': h(s), 'is_ankan': True}


# 闲家、场风东、自风南（避免手牌里出现东/南时重复计风）
RW, SW = 1, 2

CASES = []


def case(name, hand, win=None, melds=None, menzen=True, richi=False,
         tsumo=False, dealer=False, han=None, fu=None, ron=None,
         tsumo_total=None, limit=None, note=''):
    CASES.append(dict(name=name, hand=hand, win=win, melds=melds or [],
                      menzen=menzen, richi=richi, tsumo=tsumo, dealer=dealer,
                      han=han, fu=fu, ron=ron, tsumo_total=tsumo_total,
                      limit=limit, note=note))


# ══════════════════════════════════════════════════════════════
# 一、基本役种 + 符数 + 点数
# ══════════════════════════════════════════════════════════════

# 平和 + 断幺九（全顺子、雀头 5s、两面待）
case('平和+断幺九 门清荣和', '234m 456m 678p 234s 55s', win='4s',
     han=2, fu=30, ron=2000)

# 食断：副露碰 5s，全手无幺九
# ★手牌一律 14 张，且**已包含**副露那 3 张★（analyze_yaku_detail 的接口约定）
case('食断 副露碰5s', '234m 456m 678p 555s 88s', win='8s',
     melds=[pon('555s')], menzen=False, han=1, fu=30, ron=1000,
     note='雀魂有食断')

# 平和（含 1m/9p 排除断幺九）
case('平和 门清荣和', '123m 456m 789p 234s 55s', win='4s',
     han=1, fu=30, ron=1000)

# 立直 + 门清自摸 + 平和 + 断幺九 = 4番20符
case('立直自摸平和断幺', '234m 456m 678p 234s 55s', win='4s',
     richi=True, tsumo=True, han=4, fu=20, tsumo_total=5200)

# 七对子 25 符
case('七对子 门清荣和', '11m 22m 33p 44p 55s 66s 77s', win='7s',
     han=2, fu=25, ron=1600)

# 混一色 副露（食い下がり 3→2）
case('混一色 副露碰9m', '234m 456m 789m 999m 白白', win='4m',
     melds=[pon('999m')], menzen=False, han=2, fu=30, ron=2000)

# 清一色 副露（6→5）+ 一气通贯 副露（2→1）= 6番 跳满
case('清一色+一气 副露', '123m 456m 789m 999m 11m', win='9m',
     melds=[pon('999m')], menzen=False, han=6, ron=12000, limit='跳满')

# 三色同顺 副露（2→1）
case('三色同顺 副露', '234m 234p 234s 678m 99p', win='8m',
     melds=[pon('678m')], menzen=False, han=1, fu=30, ron=1000)

# 一气通贯 副露（2→1）
case('一气通贯 副露', '123m 456m 789m 99m 555p', win='9m',
     melds=[pon('555p')], menzen=False, han=1, fu=30, ron=1000)

# 对对和 + 三暗刻，门清荣和 4番50符 → 满贯
case('对对和三暗刻 门清荣和', '111m 333p 555s 777s 99m', win='7s',
     han=4, fu=50, ron=8000, limit='满贯')

# 国士无双（单倍）：和牌前已有白对子，和的是中 ⇒ 不是十三面
case('国士无双', '19m 19p 19s 东南西北 白白 发中', win='中',
     han=0, ron=32000, limit='役满')

# 国士十三面（双倍）：和牌前 13 种各一张
case('国士十三面', '19m 19p 19s 东南西北白发中 白', win='白',
     han=0, ron=64000, limit='2倍役满')

# ══════════════════════════════════════════════════════════════
# 二、切上满贯检验点（雀魂段位场**没有**切上满贯）
# ══════════════════════════════════════════════════════════════
# 立直+平和+断幺九+一杯口 = 4番30符 → base 1920 → 雀魂 7700（不是 8000）
case('★4番30符 切上满贯检验', '234m 234m 678p 678s 55s', win='2m',
     richi=True, han=4, fu=30, ron=7700,
     note='雀魂无切上满贯，base 1920 不进满贯')

# 3番60符 → base 1920 → 雀魂 7700
# 立直+平和+断幺九 = 3番，但平和荣和只能 30符，造 60符要刻子 ⇒ 用对对和系
# 立直 + 混一色(门清3) = 4番… 改用「立直+断幺+役牌中」门清荣和
# 立直1 + 断幺1 + 中1 = 3番，刻子 中 暗刻(yaochu)8 + 门清荣和10 + 底20 = 38→40
# 3番40符 base=1280 → 5200。不用这条。
# 3番60符：立直1+断幺1+平和1 不行。用 立直+断幺+一杯口 = 3番，暗刻
# 直接跳过，4番30符已经覆盖 1920 边界。

# 3番70符 那档改成「满贯封顶」正向验证：4番40符 base=2560 > 2000 ⇒ 满贯
# 三色同顺2 + 断幺九1 + 立直1 = 4番，单骑+2 ⇒ 40符
case('4番40符 满贯封顶', '234m 234p 234s 678m 55m', win='5m',
     richi=True, han=4, fu=40, ron=8000, limit='满贯')

# ══════════════════════════════════════════════════════════════
# 三、杠 / 副露形状兼容
# ══════════════════════════════════════════════════════════════
case('明杠+混一色', '234m 456m 789m 999m 白白', win='4m',
     melds=[minkan('9999m')], menzen=False, han=2, fu=40, ron=2600,
     note='杠按 3 张计入 14 张手牌，第 4 张只在 melds 里')

case('暗杠+立直 门清', '234m 456m 789m 999m 白白', win='4m',
     melds=[ankan('9999m')], menzen=True, richi=True, han=4, fu=70, ron=8000,
     limit='满贯', note='暗杠幺九 32 符；门清+暗杠仍是门清')

# 纯牌列表形状的副露（历史踩过坑：拦截器给 list 而非 dict）
CASES.append(dict(name='副露传纯 list', hand='234m 456m 678p 555s 88s',
                  win='8s', melds=[h('555s')], menzen=False, richi=False,
                  tsumo=False, dealer=False, han=1, fu=30, ron=1000,
                  tsumo_total=None, limit=None, note='melds 元素是 list'))


def run(verbose=False):
    ok_n = fail_n = 0
    fails = []
    print('=' * 100)
    print(' YakuAnalyzer 口径验证（期望值 = 雀魂段位场 / 天凤规则，闲家）')
    print('=' * 100)
    for c in CASES:
        tiles = h(c['hand'])
        win = h(c['win'])[0] if c['win'] else None
        n_tiles = len(tiles)
        try:
            r = YA.analyze_yaku_detail(
                tiles, winning_tile=win, is_menzen=c['menzen'],
                is_richi=c['richi'], is_tsumo=c['tsumo'],
                round_wind=RW, seat_wind=SW, melds=c['melds'],
                context={'is_dealer': c['dealer']})
        except Exception as e:
            print('!! %-24s 异常 %r' % (c['name'], e))
            fail_n += 1
            fails.append((c['name'], '异常 %r' % (e,)))
            continue

        han = int(r.get('total_han') or 0)
        yk = int(r.get('yakuman') or 0)
        fu = r.get('fu')
        sc = r.get('score') or {}
        ron = sc.get('ron')
        tot = sc.get('total')
        limit = sc.get('limit') or ''
        names = r.get('names') or []
        winform = r.get('is_win_form')

        errs = []
        if not winform:
            errs.append('非和了形(%d张)' % n_tiles)
        if c['han'] is not None and han != c['han']:
            errs.append('番 %s≠%s' % (han, c['han']))
        if c['fu'] is not None and fu != c['fu']:
            errs.append('符 %s≠%s' % (fu, c['fu']))
        if c['ron'] is not None and ron != c['ron']:
            errs.append('荣 %s≠%s' % (ron, c['ron']))
        if c['tsumo_total'] is not None and tot != c['tsumo_total']:
            errs.append('自摸总 %s≠%s' % (tot, c['tsumo_total']))
        if c['limit'] is not None and limit != c['limit']:
            errs.append('等级 %s≠%s' % (limit, c['limit']))

        status = 'PASS' if not errs else 'FAIL'
        if errs:
            fail_n += 1
            fails.append((c['name'], '; '.join(errs)))
        else:
            ok_n += 1
        print('%s %-26s 形=%-5s 番=%-2d 符=%-3s 荣=%-6s 自摸总=%-6s %s'
              % (status, c['name'], winform, han, fu, ron, tot, limit))
        if errs:
            print('     ✗ %s' % '; '.join(errs))
            print('       役种=%s' % (names,))
        elif verbose:
            print('       役种=%s  符明细=%s' % (names, r.get('fu_detail')))

    print('-' * 100)
    print(' 合计 %d 项：PASS %d / FAIL %d' % (len(CASES), ok_n, fail_n))
    if fails:
        print('\n 失败清单：')
        for nm, e in fails:
            print('   · %-26s %s' % (nm, e))
    return fail_n == 0


if __name__ == '__main__':
    sys.exit(0 if run(verbose='-v' in sys.argv) else 1)
