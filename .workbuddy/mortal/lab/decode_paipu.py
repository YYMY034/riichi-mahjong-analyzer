import argparse
import glob
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
os.environ.setdefault('ZSMJ_NO_LOCK', '1')
sys.path.insert(0, ROOT)

_HONOR = {'1z': 'E', '2z': 'S', '3z': 'W', '4z': 'N',
          '5z': 'P', '6z': 'F', '7z': 'C'}
_RED = {'0m': '5mr', '0p': '5pr', '0s': '5sr'}


def load_ic():
    spec = importlib.util.spec_from_file_location(
        'ic_decode', os.path.join(ROOT, 'majsoul_interceptor.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


ic = load_ic()


def tile(t):
    if not t:
        return '?'
    t = str(t).strip()
    if t in _HONOR:
        return _HONOR[t]
    if t in _RED:
        return _RED[t]
    return t


def decode_actions(blob):
    name, payload = ic._unwrap_wrapper(blob)
    if not isinstance(payload, bytes) or not payload:
        return []
    f = ic._parse_protobuf_fields(payload)
    acts = f.get(3) or []
    if isinstance(acts, bytes):
        acts = [acts]
    out = []
    for a in acts:
        af = ic._parse_protobuf_fields(a)
        res = af.get(3)
        if not isinstance(res, bytes) or not res:
            continue
        nm, pl = ic._unwrap_wrapper(res)
        if not nm or not isinstance(pl, bytes):
            continue
        pm = ic._parse_protobuf_fields(pl)
        pm['__raw__'] = pl
        out.append((nm.lstrip('.'), pm))
    return out


def to_events(actions):
    evs = []
    known_doras = []

    def _emit_new_doras(raw_list):
        nonlocal known_doras
        dl = [tile(x) for x in raw_list]
        if not dl:
            return
        if len(dl) > len(known_doras) and dl[:len(known_doras)] == known_doras:
            for t in dl[len(known_doras):]:
                evs.append({'type': 'dora', 'dora_marker': t})
            known_doras = dl

    for nm, f in actions:
        if nm == 'lq.RecordNewRound':
            chang = int(f.get(1, 0) or 0)
            ju = int(f.get(2, 0) or 0)
            ben = int(f.get(3, 0) or 0)
            dora = f.get(4, b'')
            dora_s = ic._decode_string(dora) if isinstance(dora, bytes) else ''
            scores = ic._decode_int32_list(f.get(5)) if 5 in f else []
            liqibang = int(f.get(6, 0) or 0)
            hands = []
            for k in (7, 8, 9, 10):
                hands.append([tile(x) for x in (ic._decode_string_list(f.get(k)) if k in f else [])])
            doras = [tile(x) for x in (ic._decode_string_list(f.get(16)) if 16 in f else [])]
            if not doras and dora_s:
                doras = [tile(dora_s)]
            known_doras = list(doras)
            bakaze = 'ESWN'[chang % 4] if chang < 4 else 'E'
            oya = ju % 4
            tehais = [list(h[:13]) for h in hands]
            first_draw = None
            if len(hands[oya]) == 14:
                first_draw = hands[oya][13]
            evs.append({
                'type': 'start_kyoku',
                'bakaze': bakaze,
                'kyoku': ju + 1,
                'honba': ben,
                'kyotaku': liqibang,
                'oya': oya,
                'scores': [int(x) for x in scores],
                'dora_marker': doras[0] if doras else '?',
                'tehais': tehais,
            })
            if first_draw:
                evs.append({'type': 'tsumo', 'actor': oya, 'pai': first_draw})
        elif nm == 'lq.RecordDealTile':
            seat = int(f.get(1, 0) or 0)
            t = tile(ic._decode_string(f.get(2, b'')))
            if 6 in f:
                _emit_new_doras(ic._decode_string_list(f.get(6)))
            evs.append({'type': 'tsumo', 'actor': seat, 'pai': t})
        elif nm == 'lq.RecordDiscardTile':
            seat = int(f.get(1, 0) or 0)
            t = tile(ic._decode_string(f.get(2, b'')))
            is_liqi = bool(ic._decode_uint32(f.get(3, 0)))
            moqie = bool(ic._decode_uint32(f.get(5, 0)))
            if 8 in f:
                _emit_new_doras(ic._decode_string_list(f.get(8)))
            if is_liqi:
                evs.append({'type': 'reach', 'actor': seat})
            evs.append({'type': 'dahai', 'actor': seat, 'pai': t, 'tsumogiri': moqie})
            if is_liqi:
                evs.append({'type': 'reach_accepted', 'actor': seat})
        elif nm == 'lq.RecordChiPengGang':
            seat = int(f.get(1, 0) or 0)
            kind = int(f.get(2, 0) or 0)
            tiles = [tile(x) for x in (ic._decode_string_list(f.get(3)) if 3 in f else [])]
            froms = ic._decode_uint32_list(f.get(4)) if 4 in f else []
            if not tiles or len(tiles) != len(froms):
                continue
            consumed, called, target = [], None, None
            for i, fc in enumerate(froms):
                if int(fc) == seat:
                    consumed.append(tiles[i])
                else:
                    called = tiles[i]
                    target = int(fc)
            if kind == 0 and called and target is not None and len(consumed) == 2:
                evs.append({'type': 'chi', 'actor': seat, 'target': target, 'pai': called, 'consumed': consumed})
            elif kind == 1 and called and target is not None and len(consumed) == 2:
                evs.append({'type': 'pon', 'actor': seat, 'target': target, 'pai': called, 'consumed': consumed})
            elif kind == 2 and called and target is not None and len(consumed) == 3:
                evs.append({'type': 'daiminkan', 'actor': seat, 'target': target, 'pai': called, 'consumed': consumed})
        elif nm == 'lq.RecordAnGangAddGang':
            seat = int(f.get(1, 0) or 0)
            kind = int(f.get(2, 0) or 0)
            t = tile(ic._decode_string(f.get(3, b'')))
            if kind == 3:
                evs.append({'type': 'ankan', 'actor': seat, 'consumed': [t, t, t, t]})
            elif kind == 2:
                evs.append({'type': 'kakan', 'actor': seat, 'pai': t, 'consumed': [t, t, t]})
            if 6 in f:
                _emit_new_doras(ic._decode_string_list(f.get(6)))
        elif nm == 'lq.RecordHule':
            hules = f.get(1) or []
            if isinstance(hules, bytes):
                hules = [hules]
            deltas = ic._decode_int32_list(f.get(3)) if 3 in f else []
            last_dahai = None
            for e in reversed(evs):
                if e.get('type') == 'dahai':
                    last_dahai = e
                    break
            for h in hules:
                hf = ic._parse_protobuf_fields(h)
                seat = int(hf.get(4, 0) or 0)
                zimo = bool(ic._decode_uint32(hf.get(5, 0)))
                pai = tile(ic._decode_string(hf.get(3, b'')))
                ev = {'type': 'hora', 'actor': seat, 'pai': pai, 'deltas': [int(x) for x in deltas]}
                if not zimo and last_dahai is not None:
                    ev['target'] = last_dahai.get('actor')
                else:
                    ev['target'] = seat
                evs.append(ev)
            evs.append({'type': 'end_kyoku'})
        elif nm in ('lq.RecordNoTile', 'lq.RecordLiuJu'):
            ryk = {'type': 'ryukyoku'}
            if nm == 'lq.RecordNoTile':
                try:
                    import liqi_pb2
                    _m = liqi_pb2.RecordNoTile()
                    _m.ParseFromString(f.get('__raw__') or b'')
                    _dl = [0, 0, 0, 0]
                    for _sc in _m.scores:
                        if len(_sc.delta_scores) == 4:
                            for _i in range(4):
                                _dl[_i] += int(_sc.delta_scores[_i])
                    if any(_dl):
                        ryk['deltas'] = _dl
                except Exception:
                    pass
            evs.append(ryk)
            evs.append({'type': 'end_kyoku'})
    return evs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src', default=os.path.join(ROOT, 'logs', 'paipu'))
    ap.add_argument('--out', default=os.path.join(ROOT, 'logs', 'paipu', 'mjai'))
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    bins = sorted(glob.glob(os.path.join(args.src, '*.bin')))
    if args.limit:
        bins = bins[:args.limit]
    ok = bad = 0
    for p in bins:
        u = os.path.basename(p)[:-4]
        try:
            evs = to_events(decode_actions(open(p, 'rb').read()))
        except Exception as e:
            print('decode fail', u, str(e)[:100])
            bad += 1
            continue
        if not evs:
            bad += 1
            continue
        outp = os.path.join(args.out, u + '.mjson')
        with open(outp, 'w', encoding='utf-8') as f:
            for e in evs:
                f.write(json.dumps(e, ensure_ascii=False) + '\n')
        ok += 1
    print('decoded ok', ok, 'bad', bad, 'out', args.out)


if __name__ == '__main__':
    main()
