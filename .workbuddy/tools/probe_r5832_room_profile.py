# -*- coding: utf-8 -*-
"""r58.32 探针：浮窗房间档位（金间/银间）——两套完整策略 + 运行时切换。

## 用户原话（2026-11-04）

> 「能不能在那个浮窗上做一个选择按钮，可以选金/银之间，默认银之间，
>   然后选择之后策略也跟着变，你要把两套策略完整搞出来」

## 实锤

此前 金间=import 默认、银间=ZSMJ_ROOM 环境变量启动时一次性生效（r57.89），
当前 build SILVER_MODE=False ⇒ 人在银间打、跑的却是金间档（11-03 定性的
「配置与现实错位」）。本版：ROOM_PROFILES 两套完整常量表 + apply_room_profile
整组运行时改写 + 浮窗 🀄 按钮 + auto_config.json 持久化 + 默认银间。

## 本探针验什么

  A 两套档位都「完整」：键集相同（10 键）且每个键 gold≠silver
  B 默认档位必须是银间（ROOM_PROFILE_DEFAULT + import 后实际状态）
  C apply('gold') 后 10 个常量逐个等于 gold 档（防"半套应用"）
  D 非法档位 no-op（返回 None 且 10 常量一个不变）
  E 持久化往返：auto_config_save(room_mode) → _room_mode_initial 读回
    （写 tmp 文件，绝不碰真实 auto_config.json）
  F UI 接线：浮窗按钮文字/颜色映射、set_room_mode、主程序回调、
    callbacks 注入键、启动恢复消息带档位
  G apply 后真实消费点生效：SILVER_MODE 全局翻转 + get_room_profile

用法：ZSMJ_NO_LOCK=1 python -X utf8 probe_r5832_room_profile.py
"""
import io
import os
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8',
                              write_through=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
SRC = os.path.join(ROOT, '日麻记牌器增强版.py')
sys.path.insert(0, ROOT)

FAILS = []


def chk(name, cond, detail=''):
    print('  [%s] %s%s' % ('PASS' if cond else 'FAIL', name,
                           ('  → ' + str(detail)) if detail else ''))
    if not cond:
        FAILS.append(name)


import importlib.util                                  # noqa: E402

_spec = importlib.util.spec_from_file_location('gui_mod_32', SRC)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)
GUI = mod.CompleteMahjongRecordEnhancedGUI
OVL = mod.MajsoulMiniOverlay

KEYS = sorted(mod.ROOM_PROFILES['gold'])

print('=== A 两套档位完整性 ===')
chk('A1 gold/silver 键集完全一致（10 键）',
    KEYS == sorted(mod.ROOM_PROFILES['silver']) and len(KEYS) == 10, KEYS)
diff = [k for k in KEYS if mod.ROOM_PROFILES['gold'][k] != mod.ROOM_PROFILES['silver'][k]]
chk('A2 每个键两档取值必须不同（无同值摆设）',
    len(diff) == 10, '同值键=%s' % (set(KEYS) - set(diff)))

print('=== B 默认银间 ===')
chk('B1 ROOM_PROFILE_DEFAULT == silver', mod.ROOM_PROFILE_DEFAULT == 'silver', '')
chk('B2 import 后当前档位 = silver', mod.get_room_profile() == 'silver', '')
chk('B3 当前 SILVER_MODE = True', mod.SILVER_MODE is True, '')
_ok_s = True
_bad_s = []
for k in KEYS:
    if getattr(mod, k) != mod.ROOM_PROFILES['silver'][k]:
        _ok_s = False
        _bad_s.append('%s=%r' % (k, getattr(mod, k)))
chk('B4 import 后 10 常量逐个等于 silver 档（初始应用完整）',
    _ok_s, '; '.join(_bad_s))

print('=== C apply(gold) 整组生效（逐常量） ===')
old = mod.apply_room_profile('gold')
chk('C1 返回旧档位 silver', old == 'silver', '')
ok_all = True
bad = []
for k in KEYS:
    cur = getattr(mod, k)
    if cur != mod.ROOM_PROFILES['gold'][k]:
        ok_all = False
        bad.append('%s=%r(期望%r)' % (k, cur, mod.ROOM_PROFILES['gold'][k]))
chk('C2 10 个常量全部等于 gold 档值', ok_all, '; '.join(bad))
chk('C3 当前档位 = gold', mod.get_room_profile() == 'gold', '')

print('=== D 非法档位 no-op ===')
snap = {k: getattr(mod, k) for k in KEYS}
r = mod.apply_room_profile('bronze')
unchanged = all(getattr(mod, k) == snap[k] for k in KEYS)
chk('D1 返回 None', r is None, '')
chk('D2 10 常量一个没动', unchanged, '')
chk('D3 档位仍 gold', mod.get_room_profile() == 'gold', '')

print('=== E 持久化往返（tmp 文件，不碰真实 auto_config.json） ===')
tmpdir = tempfile.mkdtemp(prefix='zsmj_room_')
tmp_cfg = os.path.join(tmpdir, 'auto_config.json')
real_cfg = mod._AUTO_CONFIG_FILE
mod._AUTO_CONFIG_FILE = tmp_cfg
try:
    chk('E1 无配置文件时默认银间', mod._room_mode_initial() == 'silver', '')
    mod.auto_config_save(room_mode='gold', auto_play=True)
    chk('E2 写入后 _room_mode_initial 读回 gold',
        mod._room_mode_initial() == 'gold', '')
    import json as _json
    d = _json.load(open(tmp_cfg, encoding='utf-8'))
    chk('E3 同文件共存字段不丢（auto_play 还在）',
        d.get('auto_play') is True and d.get('room_mode') == 'gold', d)
finally:
    mod._AUTO_CONFIG_FILE = real_cfg

print('=== E4 优先级：配置 > 环境变量（浮窗选择不被启动器静默推翻） ===')
os.environ['ZSMJ_ROOM'] = 'gold'
mod._AUTO_CONFIG_FILE = tmp_cfg     # tmp 里 room_mode=gold（E2 写入的）
try:
    chk('E4a 配置有 room_mode ⇒ 压过 env',
        mod._room_mode_initial() == 'gold', '')
    import json as _j2
    d2 = _j2.load(open(tmp_cfg, encoding='utf-8'))
    d2['room_mode'] = 'silver'
    _j2.dump(d2, open(tmp_cfg, 'w', encoding='utf-8'), ensure_ascii=False)
    chk('E4b 配置=银间 + env=gold ⇒ 取配置',
        mod._room_mode_initial() == 'silver', '')
    os.remove(tmp_cfg)
    chk('E4c 配置删掉 room_mode 后 env 生效',
        mod._room_mode_initial() == 'gold', '')
finally:
    os.environ.pop('ZSMJ_ROOM', None)
    mod._AUTO_CONFIG_FILE = real_cfg

print('=== F UI 接线 ===')
chk('F1 浮窗按钮文字映射（银/金）',
    OVL._ROOM_BTN_TEXT.get('silver') == '🀄银间'
    and OVL._ROOM_BTN_TEXT.get('gold') == '🀄金间', '')
chk('F2 浮窗方法齐全',
    all(hasattr(OVL, x) for x in
        ('_room_btn_text', '_on_room_toggle_click', 'set_room_mode')), '')
chk('F3 主程序回调存在',
    hasattr(GUI, '_on_room_mode_toggle'), '')
src = open(SRC, encoding='utf-8').read()
chk('F4 callbacks 注入 on_room_toggle',
    "'on_room_toggle': self._on_room_mode_toggle" in src, '')
chk('F5 启动恢复消息带档位',
    '房间档位[%s]' in src and 'room_profile_name())' in src, '')
chk('F6 浮窗创建后同步档位',
    'set_room_mode(get_room_profile())' in src, '')

print('=== G 回到 silver（还原现场） ===')
mod.apply_room_profile('silver')
chk('G1 还原成功且 SILVER_MODE=True',
    mod.get_room_profile() == 'silver' and mod.SILVER_MODE is True, '')

print('\n' + '=' * 70)
if FAILS:
    print('  %d FAIL / %d PASS' % (len(FAILS), 25 - len(FAILS)))
    for f in FAILS:
        print('   - ' + f)
    sys.exit(1)
print('  全部 PASS（25 项）')
