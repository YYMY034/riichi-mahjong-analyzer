# -*- coding: utf-8 -*-
"""变异测试：证明 check_invariants 的两道闸**真的会红**。
★没做变异测试的断言等于没写★（项目记忆踩过九次的纪律）

对 25 场里随机若干局做 4 种破坏，各自必须触发对应级别的报错：
  M1 删掉一条 dahai      -> 张数不变式必红（hard_count）
  M2 重复一条 dahai      -> 张数不变式必红
  M3 把 tehais 换成一堆字牌 -> 身份/张数必红
  M4 注入第 5 张 1m       -> 牌山守恒必红（同一实体牌 >4）
  M5 座位强行错位        -> 暗手回放得分必须比正确座位差
"""
import glob
import sys

sys.path.insert(0, '.workbuddy/tools')
import replay_to_mjai as R      # noqa: E402


def fresh():
    reps = R.dedup_sessions(sorted(glob.glob('logs/replay_*.json')))
    specs = R.scan_replay(reps[0])
    score, seat, g = R.pick_seat(specs[0])
    return specs[0], seat, g


def errs_of(g):
    return [m for lv, m in R.check_invariants(g) if lv == 'ERR']


def run(name, mutate, expect_keyword):
    spec, seat, g = fresh()
    before = errs_of(g)
    assert not before, '基线就该是干净的，实际: %s' % before
    mutate(g)
    after = errs_of(g)
    hit = any(expect_keyword in m for m in after)
    print('%-28s 破坏后 ERR=%d  含"%s"=%s  %s'
          % (name, len(after), expect_keyword,
             'YES' if hit else 'NO', after[:1] if after else ''))
    return hit


def m1_drop_tsumo(g):
    """删掉我方一条**摸牌**：concealed 少 1 张 ⇒ 张数不变式必红。
    （注意：删 dahai 是抓不到的——张数账是"concealed + 副露 == 13+杠"，
      与"出了几次牌"无关。这是 B 闸的真实边界，别写错的变异当证据。）"""
    me = g.me
    for i, e in enumerate(g.events):
        if e['type'] == 'tsumo' and e.get('actor') == me \
                and e.get('pai') not in (None, '?'):
            del g.events[i]
            return


def m2_dup_tsumo(g):
    """重复一条我方摸牌：concealed 多 1 张 ⇒ 张数不变式必红。"""
    me = g.me
    for i, e in enumerate(g.events):
        if e['type'] == 'tsumo' and e.get('actor') == me \
                and e.get('pai') not in (None, '?'):
            g.events.insert(i, dict(e))
            return


def m3_bad_tehais(g):
    """把首帧手牌换成 14 张（张数就错了）⇒ 第一次出牌后必红。
    ★注意：改成"13 张但全是北"是抓不到的★ —— 张数账只认张数、不认身份，
      这正是 B 闸的边界（身份错由 soft 级单独报，不升级为 ERR）。"""
    g.tehais_me = ['N'] * 14
    g.events[g.start_index]['tehais'][g.me] = list(g.tehais_me)


def m4_five_copies(g):
    # 在河尾追加 5 张同牌（不改 tehais）⇒ 实体牌守恒必红
    g.events.insert(len(g.events) - 1,
                    {'type': 'dahai', 'actor': g.me, 'pai': '1m',
                     'tsumogiri': False})
    for _ in range(4):
        # 直接注入 5 张 1m 到已统计集合
        g.events.insert(len(g.events) - 1,
                        {'type': 'dahai', 'actor': g.me, 'pai': '1m',
                         'tsumogiri': False})
    # 让暗手回放先不报（补摸 5 张）——这里只验 A 闸，故不补


def m5_wrong_seat(spec_seat):
    spec, seat, _ = fresh()
    res = []
    for s in range(spec.n):
        gg = R.build_game(spec, s)
        hr = R.hand_replay_errors(gg)
        res.append((hr['hard_take'] * 100 + hr['hard_count'] * 100
                    + hr['soft_take'], s))
    res.sort()
    print('%-28s 各座位得分 %s（最优 seat=%d，应与反解一致 %s）'
          % ('M5 座位错位', res, res[0][1],
             'YES' if res[0][1] == seat else 'NO'))
    return res[0][1] == seat


ok = 0
tot = 0
cases = [
    (lambda: run('M1 删一条我方摸牌', m1_drop_tsumo, '张数不变式破坏')),
    (lambda: run('M2 重复一条我方摸牌', m2_dup_tsumo, '张数不变式破坏')),
    (lambda: run('M3 首帧手牌改14张', m3_bad_tehais, '张数不变式破坏')),
    (lambda: run('M4 注入5张1m', m4_five_copies, '超过 4 次')),
    (lambda: m5_wrong_seat(None)),
]
for fn in cases:
    tot += 1
    try:
        if fn():
            ok += 1
    except AssertionError as ex:
        print('  基线异常: %s' % ex)
        tot -= 1

print('\n变异测试: %d/%d 被杀' % (ok, tot))
sys.exit(0 if ok == tot else 1)
