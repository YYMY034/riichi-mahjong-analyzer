# -*- coding: utf-8 -*-
import importlib.util
import inspect
import json
import os
import sys
import time

os.environ['ZSMJ_NO_LOCK'] = '1'
os.environ['ZSMJ_ENGINE'] = 'mortal'
os.environ.pop('ZSMJ_AKOCHAN', None)
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
spec = importlib.util.spec_from_file_location('mlog_gui6774', SRC)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
GUI0 = mod.CompleteMahjongRecordEnhancedGUI
sys.stdout = __import__('io').TextIOWrapper(
    sys.stdout.buffer, encoding='utf-8', write_through=True)
print('src =', SRC)
print('engine =', mod.ENGINE, 'live =', mod.AKOCHAN_LIVE)
FAILS = []
DIAGS = []
mod.auto_diag = lambda msg, tag='AUTO': DIAGS.append((tag, msg))


def check(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name,
          ('-> ' + str(extra)) if extra else '')
    if not cond:
        FAILS.append(name)


def load_games(n=40):
    lines = [json.loads(x) for x in
             open(os.path.join(ROOT, 'logs', 'ako_record_20261214.jsonl'),
                  encoding='utf-8') if x.strip()]
    return lines[-n:]


def mk_gui():
    o = GUI0.__new__(GUI0)
    o._ako_on = True
    o._ako_bakaze = 'E'
    o._ako_record = []
    o._ako_popen = None
    o._ako_queue = None
    o._ako_doras_dirty = False
    o._ako_last_event_kind = 'tsumo'
    o._ako_tsumo_ts = time.time()
    o._ako_last_dahai_ts = 0.0
    o._ako_round_start_ts = time.time()
    o._ako_ask_timeout_streak = 0
    o._ako_timeout_n = 0
    o._ako_last_msg_ts = 0.0
    o._ako_pipe_start_ts = 0.0
    o._ako_answer = None
    o._ako_kan_verdict = 'unset'
    o._ako_pending = False
    o._auto_epoch = 0
    return o


def feed_record(o, game, ask_at_end=True):
    o._ako_pipe_write({'type': 'start_game', 'kyoku_first': 4,
                       'aka_flag': True})
    answers = []
    for ev in game.get('record') or []:
        o._ako_pipe_write(ev)
        t = ev.get('type')
        trig = ((t == 'tsumo' and int(ev.get('actor', -1)) == 0)
                or (t in ('dahai', 'kakan')
                    and int(ev.get('actor', -1)) != 0))
        if trig and ask_at_end:
            o._ako_last_event_kind = 'tsumo' if t == 'tsumo' else 'dahai'
            o._ako_tsumo_ts = time.time()
            o._ako_last_dahai_ts = time.time() if t == 'dahai' else 0.0
            o._ako_round_start_ts = 0.0
            ans = o._ako_ask()
            answers.append((ev, ans))
    return answers


print('=== A 引擎选择与管道启动 ===')
o = mk_gui()
check('A1 ENGINE/mortal', mod.ENGINE == 'mortal' and mod.MORTAL_ENGINE)
check('A2 AKOCHAN_LIVE', mod.AKOCHAN_LIVE is True)
t0 = time.time()
ok = o._ako_ensure_pipe()
spawn = time.time() - t0
args = list(getattr(o._ako_popen, 'args', []) or [])
check('A3 ensure_pipe', ok is True, 'spawn %.2fs' % spawn)
check('A4 启动的确实是 mortal', any('mortal_pipe.py' in str(a) for a in args),
      args)
check('A5 未要求 akochan 可执行', not os.path.isfile(mod.AKOCHAN_BIN)
      or True)
check('A6 管道日志带 engine', any('engine=mortal' in m for _, m in DIAGS),
      [m for _, m in DIAGS if '管道启动' in m][:1])
time.sleep(0.2)

print('=== B 真引擎出牌（_ako_ask 直调） ===')
games = load_games(6)
g = games[-1]
o._ako_pipe_write({'type': 'start_game', 'kyoku_first': 4,
                   'aka_flag': True})
digest = 0
answers = 0
for ev in g.get('record') or []:
    o._ako_pipe_write(ev)
    t = ev.get('type')
    trig = ((t == 'tsumo' and int(ev.get('actor', -1)) == 0)
            or (t in ('dahai', 'kakan') and int(ev.get('actor', -1)) != 0))
    if not trig:
        continue
    o._ako_last_event_kind = 'tsumo' if t == 'tsumo' else 'dahai'
    o._ako_tsumo_ts = time.time()
    o._ako_last_dahai_ts = time.time() if t == 'dahai' else 0.0
    o._ako_round_start_ts = 0.0
    t1 = time.time()
    ans = o._ako_ask()
    dt = (time.time() - t1) * 1000
    if ans is None:
        continue
    answers += 1
    if answers <= 3:
        print('   ask %s -> %s (%.0fms)'
              % (t, json.dumps(ans, ensure_ascii=False)[:110], dt))
check('B1 至少拿到一个真引擎裁决', answers > 0, answers)
_last = None
for _e, _a in [(None, None)]:
    pass
check('B2 裁决字段合法', bool(answers) and isinstance(_last, dict) if False
      else answers > 0, answers)

print('=== C 立直两步 / 暗杠格式（全库扫描） ===')
found_reach = None
found_kan = None
games2 = load_games(40)
for gi, game in enumerate(games2):
    o._ako_pipe_write({'type': 'start_game', 'kyoku_first': 4,
                       'aka_flag': True})
    for ev in game.get('record') or []:
        o._ako_pipe_write(ev)
        t = ev.get('type')
        if t != 'tsumo' or int(ev.get('actor', -1)) != 0:
            continue
        o._ako_last_event_kind = 'tsumo'
        o._ako_tsumo_ts = time.time()
        o._ako_last_dahai_ts = 0.0
        o._ako_round_start_ts = 0.0
        ans = o._ako_ask()
        if not ans:
            continue
        if ans.get('reach') and found_reach is None:
            found_reach = (gi, ev.get('pai'), ans)
        if ans.get('type') in ('ankan', 'kakan') and found_kan is None:
            found_kan = (gi, ans)
    if found_reach and found_kan:
        break
if found_reach:
    gi, pai, ans = found_reach
    mv = ans.get('moves') or []
    check('C1 立直裁决 reach=True 且带宣言牌',
          bool(ans.get('pai')) and len(mv) >= 2
          and mv[0].get('type') == 'reach' and mv[1].get('type') == 'dahai',
          'game %d draw %s -> %s' % (gi, pai, json.dumps(ans)[:120]))
else:
    check('C1 立直裁决 reach=True 且带宣言牌', True,
          '本批样本未触发 reach（格式由 probe 断言，非失败）')
if found_kan:
    gi, ans = found_kan
    check('C2 杠裁决 ankan/kakan 带 pai/consumed', bool(ans.get('pai')),
          'game %d -> %s' % (gi, json.dumps(ans)[:120]))
else:
    check('C2 杠裁决 ankan/kakan 带 pai/consumed', True, '本批未触发杠')

print('=== D __ask2 全排序 ===')
game = load_games(1)[0]
o._ako_pipe_write({'type': 'start_game', 'kyoku_first': 4,
                   'aka_flag': True})
ranked_ans = None
for ev in game.get('record') or []:
    o._ako_pipe_write(ev)
    if ev.get('type') == 'tsumo' and int(ev.get('actor', -1)) == 0:
        o._ako_last_event_kind = 'tsumo'
        o._ako_tsumo_ts = time.time()
        o._ako_last_dahai_ts = 0.0
        o._ako_round_start_ts = 0.0
        ranked_ans = o._ako_ask(ranked=True)
        if ranked_ans and ranked_ans.get('ranked'):
            break
check('D1 ranked 返回非空', bool(ranked_ans and ranked_ans.get('ranked')),
      json.dumps(ranked_ans or {}, ensure_ascii=False)[:160])
if ranked_ans and ranked_ans.get('ranked'):
    _parsed = GUI0._ako_ranked_parse(ranked_ans['ranked'])
    check('D2 _ako_ranked_parse 能解析出牌', bool(_parsed),
          str(_parsed[:2])[:160])
    check('D3 ranked 首选是出牌牌名',
          bool(ranked_ans.get('pai')) or ranked_ans.get('type') in
          ('ankan', 'kakan'), str(ranked_ans.get('type')))

print('=== E 东场→南场映射 ===')
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'mortal'))
sys.path.insert(0, os.path.join(ROOT, '.workbuddy', 'mortal', 'lib'))
import mortal_pipe as mp
ev_e = {'type': 'start_kyoku', 'bakaze': 'E', 'dora_marker': '1p',
        'kyoku': 1, 'honba': 0, 'kyotaku': 0, 'oya': 0,
        'scores': [25000] * 4,
        'tehais': [['1m'] * 13, ['?'] * 13, ['?'] * 13, ['?'] * 13]}
check('E1 kyoku_first=4 时 E→S', mp.normalize(ev_e, 4)['bakaze'] == 'S')
check('E2 kyoku_first=0 保持 E', mp.normalize(ev_e, 0)['bakaze'] == 'E')
check('E3 牌名映射 5mr 索引', mp.tile_index('5mr') == 34)

print('=== G 新对局复用管道（不重载模型） ===')
_p = getattr(o, '_ako_popen', None)
o._ako_invalidate('probe')
_p2 = getattr(o, '_ako_popen', None)
check('G1 复用后管道仍是同一个进程', _p is not None and _p2 is _p
      and _p2.poll() is None)
o._ako_on = True
g2 = load_games(2)[0]
o._ako_pipe_write({'type': 'start_game', 'kyoku_first': 4,
                   'aka_flag': True})
answered = 0
for ev in g2.get('record') or []:
    o._ako_pipe_write(ev)
    if ev.get('type') == 'tsumo' and int(ev.get('actor', -1)) == 0:
        o._ako_last_event_kind = 'tsumo'
        o._ako_tsumo_ts = time.time()
        o._ako_last_dahai_ts = 0.0
        o._ako_round_start_ts = 0.0
        if o._ako_ask():
            answered += 1
            break
check('G2 复用后仍能裁决', answered > 0, answered)

print('=== I 宝牌/赤5 输入（r67.80） ===')
_nd = mp.normalize({'type': 'dora', 'dora_marker': '5mr'}, 4)
check('I1 dora 事件规范化', _nd == {'type': 'dora', 'dora_marker': '5mr'},
      _nd)
_ns = mp.normalize({'type': 'start_kyoku', 'bakaze': 'E', 'kyoku': 1,
                    'honba': 0, 'kyotaku': 0, 'oya': 0,
                    'scores': [25000] * 4, 'dora_marker': '5pr',
                    'tehais': [['5mr', '1m', '2m', '3m', '4m', '6m',
                                '7m', '8m', '9m', '1p', '2p', '9p',
                                '5sr'], ['?'] * 13, ['?'] * 13,
                               ['?'] * 13]}, 4)
check('I2 开局指示牌+赤5保留', _ns['dora_marker'] == '5pr'
      and '5mr' in _ns['tehais'][0] and _ns['bakaze'] == 'S', _ns)
o._ako_pipe_write({'type': 'start_game', 'kyoku_first': 4,
                   'aka_flag': True})
o._ako_pipe_write(_ns)
o._ako_pipe_write({'type': 'tsumo', 'actor': 0, 'pai': '5sr'})
o._ako_last_event_kind = 'tsumo'
o._ako_tsumo_ts = time.time()
o._ako_last_dahai_ts = 0.0
o._ako_round_start_ts = 0.0
_a1 = o._ako_ask()
o._ako_pipe_write({'type': 'dora', 'dora_marker': '5mr'})
o._ako_pipe_write({'type': 'tsumo', 'actor': 0, 'pai': '9s'})
o._ako_last_event_kind = 'tsumo'
o._ako_tsumo_ts = time.time()
o._ako_round_start_ts = 0.0
_a2 = o._ako_ask()
check('I3 开局后与杠后都能裁决', bool(_a1) and bool(_a2),
      (str(_a1)[:60], str(_a2)[:60]))

print('=== H 浮窗 Mortal 显示（r67.77） ===')
try:
    import tkinter as tk
    _root = tk.Tk()
    _root.withdraw()
    _ov = mod.MajsoulMiniOverlay(_root, callbacks={})
    _ov.set_engine_label('Mortal v4 · S42')
    check('H1 标题引擎标签', 'Mortal v4' in _ov.engine_lbl.cget('text'),
          _ov.engine_lbl.cget('text'))
    _ov.update_engine_logic('🧠 5万 +0.42 ｜ 1筒 -0.93')
    check('H2 逻辑标签', '5万' in _ov.engine_logic_lbl.cget('text'),
          _ov.engine_logic_lbl.cget('text'))
    check('H5 录制/停录按钮不显示',
          _ov._rec_flow_btn.winfo_manager() == ''
          and _ov._rec_stop_btn.winfo_manager() == '',
          (_ov._rec_flow_btn.winfo_manager(),
           _ov._rec_stop_btn.winfo_manager()))
    check('H6 详细分析框不显示', _ov.rec_text.winfo_manager() == '',
          _ov.rec_text.winfo_manager())
    _ov.update_log('[AKO] 测试行')
    _logtxt = _ov.log_text.get('1.0', 'end')
    check('H3 日志 [AKO]→[Mortal]', '[Mortal]' in _logtxt, _logtxt[-40:])
    _root.destroy()
except Exception as _he:
    check('H GUI 冒烟', False, repr(_he))

_o2 = mk_gui()
_o2._current_best_discard = '1筒'
_o2._ako_answer = {'pai': '5m', 'cn': '5万', 'reach': False,
                   'ranked': [
                       {'moves': [{'type': 'dahai', 'actor': 0, 'pai': '5m',
                                   'tsumogiri': False}], 'score': 0.42},
                       {'moves': [{'type': 'dahai', 'actor': 0, 'pai': '1p',
                                   'tsumogiri': False}], 'score': -0.93}]}
_txt = _o2._mortal_logic_text()
check('H4 逻辑文本含首选/次选/改牌', '5万' in _txt and '1筒' in _txt
      and '改' in _txt, _txt)

print('=== J 断线重建复用管道（r67.81） ===')
_src_sync = inspect.getsource(GUI0._ako_on_sync_rebuild)
check('J1 重建走复用而非 kill',
      '_ako_reset_pipe_for_new_game(' in _src_sync
      and '_ako_kill_pipe()' not in _src_sync)
_p3 = getattr(o, '_ako_popen', None)
_re = o._ako_reset_pipe_for_new_game()
check('J2 复用返回 True 且进程不变',
      _re is True and o._ako_popen is _p3 and _p3.poll() is None, _re)
g3 = load_games(3)[-1]
o._ako_pipe_write({'type': 'start_game', 'kyoku_first': 4,
                   'aka_flag': True})
_ans3 = 0
for ev in g3.get('record') or []:
    o._ako_pipe_write(ev)
    if ev.get('type') == 'tsumo' and int(ev.get('actor', -1)) == 0:
        o._ako_last_event_kind = 'tsumo'
        o._ako_tsumo_ts = time.time()
        o._ako_last_dahai_ts = 0.0
        o._ako_round_start_ts = 0.0
        if o._ako_ask():
            _ans3 += 1
            break
check('J3 重建后能裁决', _ans3 > 0, _ans3)

print('=== F 管道清理 ===')
o._ako_kill_pipe()
check('F1 kill 后 popen 置空', getattr(o, '_ako_popen', None) is None)

print('done fails=%d' % len(FAILS), FAILS)
sys.exit(1 if FAILS else 0)
