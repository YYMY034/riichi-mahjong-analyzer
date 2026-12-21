# -*- coding: utf-8 -*-
"""probe_r5765_seat.py —— 座位反解四级来源（r57.65）

被钉的是 `result_metrics.resolve_seats / scan_session` 的座位归属，因为
**所有"和了率/放铳率/逐日对比"的地基都在这里**。这一轮踩到的坑：

旧实现只有两级：`新局状态: my_seat=N`（非待定）→ 同场众数（待定）。
实测两个漏洞：
  ① `新局状态` 在**每场第 0 局**会写成默认值（=庄家）且**不打"待定"标记**
     ⇒ 139 局（5.87%）座位是错的，全部落在 10/21~10/25。
  ② 待定局的众数只能"猜"，而真正的答案早就写在后面：
     `座位兜底识别: my_seat = N（首次带牌摸牌，已锁定）`。

新实现按**硬到软**四级取：anchor → lock → state → mode。
  · anchor = `📥 摸牌` / `手牌 14 张` 之后的第一张出牌人（协议层锚点，
    不看任何座位字段）。实测 2361/2367 局可判定、2360 局全体票一致。
  · lock   = 程序自己锁定座位时打的那行日志。

本探针钉 22 条，其中 A 组是锚点计票（最容易写错的地方：
`armed` 必须被消费掉，否则一次摸牌会给后面所有出牌都投票）。

用法：python probe_r5765_seat.py [RESULT_METRICS_PATH]
"""
import importlib.util
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
TMP = os.path.join(ROOT, '.workbuddy', 'tmp')
RM_PATH = (sys.argv[1] if len(sys.argv) > 1
           else os.path.join(HERE, 'result_metrics.py'))

PASS = FAIL = 0


def ck(name, cond, extra=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  PASS  %s  %s' % (name, extra))
    else:
        FAIL += 1
        print('  FAIL  %s  %s' % (name, extra))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RM = load(RM_PATH, 'rm_r5765')

# ── 造事件流 ───────────────────────────────────────────────────
NR = '[雀魂拦截器][INFO] WS消息[接收]: ActionNewRound -> new_round'
MS = '[雀魂拦截器][INFO] WS消息[接收]: NotifyMatchGameStart -> match_start'
HU = '[雀魂拦截器][INFO] WS消息[接收]: ActionHule -> hule'
NT = '[雀魂拦截器][INFO] WS消息[接收]: ActionNoTile -> notile'


def draw(seat_hint=''):
    return '[雀魂拦截器][INFO] WS消息[接收]: ActionDealTile -> deal'


def mydraw(t):
    return '📥 [雀魂] 摸牌: %s' % t


def hand14():
    return '🀄 手牌更新: 14张 123456789m 11p'


def disc(seat, t='1m'):
    return '🃏 [雀魂] 玩家%d出牌: %s' % (seat, t)


def state(n):
    return '[雀魂状态][INFO] 新局状态: my_seat=%d, dealer=0, round_wind=东, tiles_count=13' % n


def lock(n):
    return '[雀魂状态][INFO] 座位兜底识别: my_seat = %d（首次带牌摸牌，已锁定）' % n


def init(dealer=0, pending=False):
    if pending:
        return ('🎴 [雀魂] 对局初始化: 4人麻将 庄家=%d 场风=东 本场=0 供托=0 '
                '我的座位=待定（起手张数与庄家座位矛盾，等首次摸牌锁定）' % dealer)
    return ('🎴 [雀魂] 对局初始化: 4人麻将 庄家=%d 场风=东 本场=0 供托=0 我的座位=%d'
            % (dealer, dealer))


def run(events, name):
    """把事件流写成临时 session 文件，跑真正的 scan_session + resolve_seats。

    ★不要 os.remove★ 本环境有「安全删除」闸门（同一回合删满 50 个就拦），
    一次删 20+ 个夹具会把脚本中途打死（实测 `SAFE_DELETE_BULK_CONFIRM_REQUIRED`）。
    改成一个固定路径反复覆盖 ⇒ 零删除。
    """
    os.makedirs(TMP, exist_ok=True)
    path = os.path.join(TMP, '_probe_r5765_fixture.json')
    with io.open(path, 'w', encoding='utf-8') as fh:
        json.dump({'events': [{'details': {'message': m}} for m in events]}, fh,
                  ensure_ascii=False)
    ms = RM.scan_session(path)
    RM.resolve_seats(ms)
    return [k for mt in ms for k in mt['kyokus']]


print('=' * 80)
print('probe_r5765_seat —— 座位四级来源  被测: %s' % os.path.basename(RM_PATH))
print('=' * 80)

# ── A 锚点计票 ────────────────────────────────────────────────
print('\n[A] 锚点计票（`摸牌 → 第一张出牌` = 我）')
ks = run([MS, NR, init(), mydraw('8万'), disc(2), disc(1), disc(3), HU], 'A1')
ck('A1 摸牌后第一张出牌计 1 票', ks and dict(ks[0]['anchor_votes']) == {2: 1},
   dict(ks[0]['anchor_votes']) if ks else 'no kyoku')

ks = run([MS, NR, init(), mydraw('8万'), disc(2), mydraw('9万'), disc(2), disc(0), HU], 'A2')
ck('A2 只有摸牌之后那一张才投（中间那张不投）',
   ks and dict(ks[0]['anchor_votes']) == {2: 2}, dict(ks[0]['anchor_votes']) if ks else '')

ks = run([MS, NR, init(), hand14(), disc(3), HU], 'A3')
ck('A3 手牌14张 也算摸牌信号', ks and dict(ks[0]['anchor_votes']) == {3: 1},
   dict(ks[0]['anchor_votes']) if ks else '')

ks = run([MS, NR, init(), disc(1), disc(2), HU], 'A4')
ck('A4 没有摸牌信号时不计票', ks and sum(ks[0]['anchor_votes'].values()) == 0,
   dict(ks[0]['anchor_votes']) if ks else '')

ks = run([MS, NR, init(), mydraw('1万'), disc(1), hand14(), disc(1), hand14(), disc(1), HU], 'A5')
ck('A5 三次摸牌三次出牌 ⇒ 同一座位 3 票', ks and ks[0]['anchor_votes'].get(1) == 3,
   dict(ks[0]['anchor_votes']) if ks else '')

# ── B 优先级 ─────────────────────────────────────────────────
print('\n[B] 优先级 anchor > lock > state > mode')
# ★夹具要点★ 锚点要 ≥3 票才会被采信，所以"压过"类断言必须给够 3 次摸牌。
ks = run([MS, NR, init(), state(0), lock(0)]
         + [mydraw('1万'), disc(2)] * 3 + [HU], 'B1')
ck('B1 锚点压过 state 与 lock', ks and ks[0]['my_seat'] == 2 and ks[0]['seat_src'] == 'anchor',
   (ks[0]['my_seat'], ks[0]['seat_src']) if ks else '')

ks = run([MS, NR, init(), state(0), lock(3), HU], 'B2')
ck('B2 无锚点时 lock 压过 state', ks and ks[0]['my_seat'] == 3 and ks[0]['seat_src'] == 'lock',
   (ks[0]['my_seat'], ks[0]['seat_src']) if ks else '')

ks = run([MS, NR, init(), state(1), HU], 'B3')
ck('B3 无锚点无 lock 时用 state', ks and ks[0]['my_seat'] == 1 and ks[0]['seat_src'] == 'state',
   (ks[0]['my_seat'], ks[0]['seat_src']) if ks else '')

ks = run([MS, NR, init(pending=True), state(0), NR, init(), state(2), HU, HU], 'B4')
ck('B4 待定局无锚点无 lock ⇒ 用同场众数(mode)',
   ks and ks[0]['my_seat'] == 2 and ks[0]['seat_src'] == 'mode',
   [(k['my_seat'], k['seat_src']) for k in ks] if ks else '')

# ── C 阈值 ───────────────────────────────────────────────────
print('\n[C] 锚点阈值（≥3 票 且 ≥60%）')
ks = run([MS, NR, init(), state(0), mydraw('1万'), disc(2), hand14(), disc(2), HU], 'C1')
ck('C1 只有 2 票 ⇒ 不采信（回落 state）',
   ks and ks[0]['seat_src'] == 'state' and ks[0]['my_seat'] == 0,
   (ks[0]['my_seat'], ks[0]['seat_src']) if ks else '')

ks = run([MS, NR, init(), mydraw('1万'), disc(2), hand14(), disc(2), hand14(), disc(2), HU], 'C2')
ck('C2 3 票全一致 ⇒ 采信', ks and ks[0]['seat_src'] == 'anchor' and ks[0]['my_seat'] == 2,
   (ks[0]['my_seat'], ks[0]['seat_src']) if ks else '')

ev = [MS, NR, init()]
for s in (2, 2, 2, 1, 1):
    ev += [mydraw('1万'), disc(s)]
ev += [HU]
ks = run(ev, 'C3')
ck('C3 5 票里 3 票(60%) ⇒ 采信为 2',
   ks and ks[0]['seat_src'] == 'anchor' and ks[0]['my_seat'] == 2,
   (ks[0]['my_seat'], dict(ks[0]['anchor_votes'])) if ks else '')

ev = [MS, NR, init()]
for s in (2, 2, 2, 1, 1, 1):
    ev += [mydraw('1万'), disc(s)]
ev += [HU]
ks = run(ev, 'C4')
ck('C4 6 票里 3 票(50%) ⇒ 不采信',
   ks and ks[0]['seat_src'] != 'anchor',
   (ks[0]['my_seat'], dict(ks[0]['anchor_votes'])) if ks else '')

# ── D 标记语义 ───────────────────────────────────────────────
print('\n[D] seat_fixed / seat_changed 语义')
ks = run([MS, NR, init(pending=True), state(0), mydraw('1万'), disc(1), HU], 'D1')
ck('D1 待定 ⇒ seat_fixed=1', ks and ks[0]['seat_fixed'] is True, ks[0]['seat_fixed'] if ks else '')

ks = run([MS, NR, init(), mydraw('1万'), disc(1), HU], 'D2')
ck('D2 完全没有 state 行 ⇒ seat_fixed=1',
   ks and ks[0]['seat_fixed'] is True, ks[0]['seat_fixed'] if ks else '')

ks = run([MS, NR, init(), state(1), mydraw('1万'), disc(1), HU], 'D3')
ck('D3 state 可用且与最终一致 ⇒ seat_fixed=0 且 seat_changed=0',
   ks and ks[0]['seat_fixed'] is False and ks[0]['seat_changed'] is False,
   (ks[0]['seat_fixed'], ks[0]['seat_changed']) if ks else '')

ks = run([MS, NR, init(), state(0)] + [mydraw('1万'), disc(3)] * 3 + [HU], 'D4')
ck('D4 state 报 0、锚点证明是 3 ⇒ seat_changed=1（真 bug 的量）',
   ks and ks[0]['seat_changed'] is True and ks[0]['my_seat'] == 3,
   (ks[0]['my_seat'], ks[0]['seat_changed']) if ks else '')

# ── E 确定性 ─────────────────────────────────────────────────
print('\n[E] 确定性与内部一致性')
ev = [MS, NR, init(), mydraw('1万'), disc(2), hand14(), disc(2), hand14(), disc(2), HU,
      NR, init(), state(2), mydraw('1万'), disc(2), HU]
r1 = run(ev, 'E1a')
r2 = run(ev, 'E1b')
sig1 = [(k['my_seat'], k['seat_src'], tuple(sorted(k['anchor_votes'].items()))) for k in r1]
sig2 = [(k['my_seat'], k['seat_src'], tuple(sorted(k['anchor_votes'].items()))) for k in r2]
ck('E1 同一事件流跑两次结果完全一致', sig1 == sig2, sig1)

# ── F 真实数据不变量 ─────────────────────────────────────────
print('\n[F] 真实数据不变量（只读 logs/result_metrics.csv）')
CSV = os.path.join(ROOT, 'logs', 'result_metrics.csv')
if os.path.exists(CSV):
    import csv as _csv
    rows = list(_csv.DictReader(open(CSV, encoding='utf-8-sig')))
    ck('F1 行数 2367', len(rows) == 2367, len(rows))
    srcs = set(r['seat_src'] for r in rows)
    ck('F2 座位来源只出现 anchor/state/lock', srcs <= {'anchor', 'state', 'lock'}, srcs)
    na = sum(1 for r in rows if r['seat_src'] == 'anchor')
    ck('F3 锚点覆盖率 >98%', na / float(len(rows)) > 0.98, '%.2f%%' % (100.0 * na / len(rows)))
    # 同一场内座位恒定（这是"座位在一场内恒定"的前提，锚点必须满足）
    bad = 0
    seen = {}
    for r in rows:
        key = (r['source'], r['match_idx'])
        seen.setdefault(key, set()).add(r['my_seat'])
    bad = sum(1 for v in seen.values() if len(v) > 1)
    ck('F4 同一场内座位恒定（违反的场次数=0）', bad == 0, 'bad=%d / %d 场' % (bad, len(seen)))
    # 庄家标志必须与"庄家==我"完全一致（第三方来源交叉验证在 audit_seat_truth 里）
    ck('F5 seat_changed 只出现在 10/21~10/25',
       all(r['source'].split('_')[1] < '20261026'
           for r in rows if r['seat_changed'] == '1'),
       sum(1 for r in rows if r['seat_changed'] == '1'))
else:
    ck('F1 logs/result_metrics.csv 存在', False, CSV)

print('\n汇总: %d PASS / %d FAIL' % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
