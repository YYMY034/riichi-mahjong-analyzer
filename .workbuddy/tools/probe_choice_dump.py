# -*- coding: utf-8 -*-
"""评分重构的回归基线：逐决策出牌必须逐张一致。

用法：
  <python> probe_choice_dump.py before   # 重构前跑，存 _choice_before.json
  <python> probe_choice_dump.py after    # 重构后跑，与 before 逐项比对
"""
import json
import sys
import threading

import bb_sim2 as S

sys.stdout.reconfigure(encoding='utf-8')

N = 4


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else 'before'
    mod = S.load_mod()
    GUI = mod.CompleteMahjongRecordEnhancedGUI

    # 记录每次决策：选中的牌 + Top3 候选（重构后才有 phi/score 明细）
    CHOICES = []
    _orig = GUI._smart_discard_analysis_core

    def _wrap(self, *a, **kw):
        r = _orig(self, *a, **kw)
        try:
            cands = getattr(self, '_last_candidates', None) or []
            CHOICES.append({
                'best': getattr(self, '_current_best_discard', None),
                'top': [(str(c.get('tile')), round(float(c.get('total_score') or 0), 6))
                        for c in cands[:5]],
                'n': len(cands),
            })
        except Exception as e:
            CHOICES.append({'err': repr(e)})
        return r

    GUI._smart_discard_analysis_core = _wrap

    bb = S.BlackBox(mod, GUI)
    rows = []

    def run():
        for i in range(N):
            rows.append(S.simulate_one(9000 + i, 'bb', bb, mod))

    th = threading.Thread(target=run, daemon=True)
    th.start()
    bb.app.root.after(200, lambda: None)

    def _watch():
        if th.is_alive():
            bb.app.root.after(150, _watch)
        else:
            bb.app.root.quit()
    bb.app.root.after(150, _watch)
    bb.app.root.mainloop()
    th.join(timeout=30)
    bb.close()

    out = {'tag': tag,
           'games': [[r['seed'], r['our_delta'], r['our_han'], r['result']]
                     for r in rows],
           'choices': CHOICES}
    fn = '_choice_%s.json' % tag
    with open(fn, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('决策 %d 次；对局 %s' % (len(CHOICES),
                                [(g[0], g[1], g[2], g[3]) for g in out['games']]))
    print('→ %s' % fn)

    if tag == 'after':
        try:
            with open('_choice_before.json', encoding='utf-8') as f:
                b = json.load(f)
        except Exception as e:
            print('!! 找不到 before：%r' % e)
            return 1
        ok = True
        if len(b['choices']) != len(CHOICES):
            print('!! 决策次数不同 before=%d after=%d'
                  % (len(b['choices']), len(CHOICES)))
            ok = False
        for i, (x, y) in enumerate(zip(b['choices'], CHOICES)):
            if x.get('best') != y.get('best'):
                print('!! 第%d次决策出牌不同 before=%s after=%s'
                      % (i, x.get('best'), y.get('best')))
                ok = False
                if i > 40:
                    break
        if b['games'] != out['games']:
            print('!! 对局结果不同')
            print('   before', b['games'])
            print('   after ', out['games'])
            ok = False
        print('\n%s' % ('回归通过：逐决策出牌 + 对局结果完全一致' if ok
                        else '回归失败'))
        return 0 if ok else 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
