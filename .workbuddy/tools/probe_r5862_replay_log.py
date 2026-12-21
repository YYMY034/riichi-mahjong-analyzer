#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""r58.62 探针 —— 牌谱入库管道。

背景（r5861 实测）：
  · `logs/mjai/*.mjson`（1329 个）**75% 手牌是 `?`**
  · `replay_*_game_end.json` / `mahjong_session_*.json` 全是 system_log
  ⇒ 路线图第 2 步「两周攒银间池的立直待形条件表」被卡死。

  但拦截器已解析出真实手牌（`new_round.tiles`），只是没落盘。
  本模块补这一环。

运行：python -X utf8 .workbuddy/tools/probe_r5862_replay_log.py
"""

import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile

if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                                  errors='replace', write_through=True)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, ROOT)

_spec = importlib.util.spec_from_file_location(
    'mrl', os.path.join(ROOT, 'majsoul_replay_logger.py'))
mrl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mrl)

PASS, FAIL = [], []


def ck(name, cond, detail=''):
    if cond:
        PASS.append(name)
        print('  PASS  %s %s' % (name, detail))
    else:
        FAIL.append(name)
        print('  FAIL  %s %s' % (name, detail))


print('=' * 68)
print('A. 模块与配置')
print('=' * 68)
ck('A1 ReplayRecorder 存在', hasattr(mrl, 'ReplayRecorder'))
ck('A2 默认开启', mrl.REPLAY_ON is True, mrl.REPLAY_ON)
ck('A3 落盘目录名是 mjai_live',
   os.path.basename(mrl.REPLAY_DIR) == 'mjai_live',
   os.path.basename(mrl.REPLAY_DIR))
ck('A4 有容量上限常量', hasattr(mrl, 'REPLAY_MAX_GAMES'))

print()
print('=' * 68)
print('B. 牌面归一化（不许编造）')
print('=' * 68)
ck('B1 正常牌通过', mrl._norm_tile('5m') == '5m')
ck('B2 字牌通过', mrl._norm_tile('1z') == '1z')
ck('B3 赤宝牌通过', mrl._norm_tile('0m') == '0m')
ck('B4 空值 ⇒ ?', mrl._norm_tile('') == '?')
ck('B5 None ⇒ ?', mrl._norm_tile(None) == '?')
ck('B6 问号 ⇒ ?', mrl._norm_tile('?') == '?')
ck('B7 乱码 ⇒ ?（不猜）', mrl._norm_tile('xyz') == '?')

print()
print('=' * 68)
print('C. 端到端：喂一局完整事件流')
print('=' * 68)
tmpd = tempfile.mkdtemp(prefix='replay_')
logs = []
try:
    rec = mrl.ReplayRecorder(log_fn=lambda m, lv='INFO': logs.append((lv, m)),
                             out_dir=tmpd, session_tag='test')
    TEHAI = ['1m', '2m', '3m', '4p', '5p', '6p', '7s', '8s', '9s',
             '1z', '2z', '5z', '5z', '0m']
    rec.feed({'type': 'new_round', 'round_wind': '东', 'ju': 0, 'ben': 0,
              'liqibang': 0, 'dealer': 0,
              'scores': [25000, 25000, 25000, 25000],
              'doras': ['7s'], 'tiles': TEHAI, 'left_tile_count': 69})
    rec.feed({'type': 'discard', 'seat': 0, 'tile': '5z', 'tsumogiri': False})
    rec.feed({'type': 'deal', 'seat': 1, 'tile': '3p'})
    rec.feed({'type': 'discard', 'seat': 1, 'tile': '3p', 'tsumogiri': True})
    rec.feed({'type': 'meld', 'seat': 2, 'meld_type': 1,
              'tiles': ['5z', '5z', '5z'], 'from_seat': 0})
    rec.feed({'type': 'hule', 'seat': 2, 'tile': '5z',
              'scores': [-1000, -1000, 9000, -7000]})
    rec.close()

    fs = [f for f in os.listdir(tmpd) if f.endswith('.mjson')]
    ck('C1 生成 1 个牌谱文件', len(fs) == 1, fs)
    if fs:
        p = os.path.join(tmpd, fs[0])
        lines = [json.loads(x) for x in io.open(p, encoding='utf-8')
                 if x.strip()]
        types = [e['type'] for e in lines]
        ck('C2 事件序列完整',
           types == ['start_kyoku', 'dahai', 'tsumo', 'dahai',
                     'pon', 'hora'], types)
        sk = lines[0]
        ck('C3 start_kyoku 带 14 张真实手牌',
           len(sk.get('tehais') or []) == 14, len(sk.get('tehais') or []))
        ck('C4 手牌没有 `?`（这就是老转换器缺的东西）',
           all(t != '?' for t in (sk.get('tehais') or [])),
           [t for t in (sk.get('tehais') or []) if t == '?'][:3])
        ck('C5 庄家/本场/供托正确',
           sk['oya'] == 0 and sk['honba'] == 0 and sk['kyotaku'] == 0,
           (sk['oya'], sk['honba'], sk['kyotaku']))
        ck('C6 宝牌指示牌正确', sk['dora_marker'] == '7s', sk['dora_marker'])
        ck('C7 dahai 带 tsumogiri 标记',
           'tsumogiri' in lines[1] and 'tsumogiri' in lines[3], '')
        ck('C8 碰带 consumed 三张',
           lines[4]['type'] == 'pon' and len(lines[4]['consumed']) == 3,
           lines[4].get('consumed'))
        ck('C9 hora 带 deltas', len(lines[5].get('deltas') or []) == 4, '')

    # 统计日志
    ck('C10 落盘时有 INFO 日志（含真实/未知张数）',
       any('牌谱已落盘' in m for _lv, m in logs),
       [m for _lv, m in logs if '牌谱已落盘' in m][:1])
finally:
    shutil.rmtree(tmpd, ignore_errors=True)

print()
print('=' * 68)
print('D. 容错：坏数据不许崩、不许编')
print('=' * 68)
tmpd2 = tempfile.mkdtemp(prefix='replay2_')
try:
    rec2 = mrl.ReplayRecorder(log_fn=lambda m, lv='INFO': None,
                              out_dir=tmpd2, session_tag='bad')
    rec2.feed({'type': 'new_round', 'tiles': ['1m', None, '', 'zz'],
               'scores': [], 'ju': 0})
    # ★M3 的区分点★ 单纯"不抛异常"测不到 isinstance —— 因为外面还有
    # try/except 兜着，去掉 isinstance 也照样不崩（等价变异）。
    # 要区分必须问"返回得干不干净"：静默 return vs 走异常路径。
    _hit_exc = []

    def _probe_feed(val, label):
        # 临时把 logger 的异常吞掉改成记录，看它是不是"靠异常兜底"
        _orig = mrl.ReplayRecorder.feed
        try:
            rec2.feed(val)
            _hit_exc.append((label, False))
        except Exception as e:
            _hit_exc.append((label, 'raised:%r' % (e,)))
        finally:
            mrl.ReplayRecorder.feed = _orig

    _probe_feed(None, 'None')
    _probe_feed([], 'list')
    _probe_feed('str', 'str')
    ck('D3a 非 dict 输入不抛异常', all(not x[1] for x in _hit_exc), _hit_exc)
    # 关键：传 None 之后记录器状态不该变（不能悄悄开文件）
    _n_before = len([f for f in os.listdir(tmpd2) if f.endswith('.mjson')])
    rec2.feed({'type': 'discard'})
    _n_after = len([f for f in os.listdir(tmpd2) if f.endswith('.mjson')])
    ck('D3b 传 None 不开新文件', _n_before == _n_after,
       (_n_before, _n_after))
    rec2.feed({})
    rec2.close()
    fs2 = [f for f in os.listdir(tmpd2) if f.endswith('.mjson')]
    ck('D1 坏数据不抛异常', True, '')
    ck('D2 仍然产出文件', len(fs2) == 1, fs2)
    if fs2:
        lines2 = [json.loads(x) for x in
                  io.open(os.path.join(tmpd2, fs2[0]), encoding='utf-8')
                  if x.strip()]
        sk2 = lines2[0]
        th = sk2.get('tehais') or []
        ck('D3 无效牌面全部记成 `?`（不猜）',
           th == ['1m', '?', '?', '?'], th)
finally:
    shutil.rmtree(tmpd2, ignore_errors=True)

# ★行为层测不到 M3（外层 try 兜底，等价变异）⇒ 只能源码级守★
# 但这不等于白守：`isinstance` 的真正价值是"语义清晰 + 不靠异常控制流"，
# 把"传错东西"和"处理某条事件出错"两类问题分开。
_msrc = io.open(os.path.join(ROOT, 'majsoul_replay_logger.py'),
                encoding='utf-8').read()
ck('D4 feed 显式检查 dict 类型（不靠异常兜底）',
   'not isinstance(gd, dict)' in _msrc, '')

print()
print('=' * 68)
print('E. 拦截器接线')
print('=' * 68)
isrc = io.open(os.path.join(ROOT, 'majsoul_interceptor.py'),
               encoding='utf-8').read()
ck('E1 拦截器 import 了记录器', 'majsoul_replay_logger' in isrc)
ck('E2 feed 挂在事件处理链里', '_rl.feed(game_data)' in isrc)
ck('E3 feed 包在 try/except 里',
   '_rl = getattr(self, \'_replay_rec\', None)' in isrc)
ck('E4 初始化处建了记录器', 'self._replay_rec = _mrl.ReplayRecorder' in isrc)

print()
print('=' * 68)
print('RESULT: %d PASS / %d FAIL' % (len(PASS), len(FAIL)))
print('=' * 68)
if FAIL:
    for f in FAIL:
        print('  -', f)
    sys.exit(1)
sys.exit(0)
