# -*- coding: utf-8 -*-
import os, traceback

BASE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(BASE, '日麻记牌器增强版.py')
LOG = os.path.join(BASE, 'patch_gate_r5818.log')
OUT = []


def w(m):
    OUT.append(str(m))


def main():
    raw = open(T, 'rb').read()
    if raw.startswith(b'\xef\xbb\xbf'):
        enc = 'utf-8-sig'
    else:
        enc = 'utf-8'
        try:
            raw.decode('utf-8')
        except Exception:
            enc = 'gbk'
    text = raw.decode(enc)
    crlf = '\r\n' in text
    s = text.replace('\r\n', '\n')

    a1 = 'def _safety_gate_pick(cls, results, top, dead_ids, sh_of):'
    b1 = ('def _safety_gate_pick(cls, results, top, dead_ids, sh_of,\n'
          '                          danger_of=None):')

    a2 = ('                    _picks = self._safety_gate_pick(\n'
          '                        results, _t1s, _dead_ids, _sh_after_sg)')
    b2 = ('                    _picks = self._safety_gate_pick(\n'
          '                        results, _t1s, _dead_ids, _sh_after_sg,\n'
          '                        lambda _rr: self._danger_of_result(_rr, riichi_now))')

    a3 = ('            for r in results:\n'
          '                if r is top or id(r) in dead_ids:\n'
          '                    continue\n'
          '                s = sh_of(r)\n'
          '                if s is None or s > _sh_top:\n'
          '                    continue\n'
          '                return r\n')
    b3 = (a3 +
          '            if danger_of is not None:\n'
          '                _dt = None\n'
          '                try:\n'
          '                    _dt = danger_of(top)\n'
          '                except Exception:\n'
          '                    _dt = None\n'
          '                if _dt is not None:\n'
          '                    _bestb = None\n'
          '                    _bestd = None\n'
          '                    for r2 in results:\n'
          '                        if r2 is top or id(r2) in dead_ids:\n'
          '                            continue\n'
          '                        s2 = sh_of(r2)\n'
          '                        if s2 is None or s2 > _sh_top + 1:\n'
          '                            continue\n'
          '                        try:\n'
          '                            _d2 = danger_of(r2)\n'
          '                        except Exception:\n'
          '                            continue\n'
          '                        if _d2 is None or _dt - _d2 < 3:\n'
          '                            continue\n'
          '                        if _bestb is None or _d2 < _bestd:\n'
          '                            _bestb = r2\n'
          '                            _bestd = _d2\n'
          '                    if _bestb is not None:\n'
          '                        return _bestb\n')

    edits = [(a1, b1), (a2, b2), (a3, b3)]
    ok = True
    for i, (a, b) in enumerate(edits, 1):
        c = s.count(a)
        w('anchor%d count=%d' % (i, c))
        if c != 1:
            ok = False
    if not ok:
        w('ABORT anchor mismatch')
        return
    for a, b in edits:
        s = s.replace(a, b, 1)

    try:
        compile(s, T, 'exec')
        w('COMPILE_OK')
    except Exception:
        w('COMPILE_FAIL')
        w(traceback.format_exc())
        return

    bak = T + '.bak_r5818'
    if not os.path.exists(bak):
        open(bak, 'wb').write(raw)
        w('BACKUP_OK ' + bak)
    else:
        w('BACKUP_EXISTS')

    out = s.replace('\n', '\r\n') if crlf else s
    data = out.encode(enc)
    open(T, 'wb').write(data)
    w('WROTE bytes=%d crlf=%s enc=%s' % (len(data), crlf, enc))
    i = s.find('_bestb')
    w('SNIPPET>>>')
    w(s[max(0, i - 200):i + 400])
    w('DONE')


try:
    main()
except Exception:
    w('EXCEPTION')
    w(traceback.format_exc())
finally:
    open(LOG, 'w', encoding='utf-8').write('\n'.join(OUT))
    print('\n'.join(OUT))
