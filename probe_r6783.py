import importlib.util
import sys

spec = importlib.util.spec_from_file_location('ic6783', 'majsoul_interceptor.py')
ic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ic)
Ex = ic.MajsoulGameStateExtractor
sys.stdout = __import__('io').TextIOWrapper(sys.stdout.buffer, encoding='utf-8', write_through=True)
FAILS = []


def chk(name, cond, extra=''):
    print(('PASS' if cond else 'FAIL'), name, ('-> ' + str(extra)) if extra else '')
    if not cond:
        FAILS.append(name)


def base_round():
    return {'type': 'new_round', 'chang': 0, 'ju': 0, 'ben': 1,
            'liqibang': 0, 'tiles': ['1m'] * 13,
            'scores': [29000, 23000, 21000, 27000], 'dora': '1p',
            'doras': ['1p'], 'dealer': 0, 'round_wind': '东',
            'left_tile_count': 70, 'operation': {'types': [], 'combinations': []}}


def mk(confirmed=True):
    g = Ex()
    g.my_seat = 3
    g.my_seat_confirmed = confirmed
    g.game_initialized = True
    return g


g = mk(True)
g.process_message(base_round())
chk('R1 东1连庄（ben=1）不释放座位锁定', g.my_seat_confirmed is True)

g = mk(True)
gd = base_round(); gd['ben'] = 0; gd['scores'] = [25000] * 4
g.process_message(gd)
chk('R2 真正新对局（ben0+全25000）释放座位锁定', g.my_seat_confirmed is False)

g = mk(True)
gd = base_round(); gd['liqibang'] = 1; gd['ben'] = 0
gd['scores'] = [25000] * 4
g.process_message(gd)
chk('R3 东1 场上有供托 ⇒ 不当作新对局', g.my_seat_confirmed is True)

g = mk(False)
g.process_message(base_round())
chk('R4 原本未锁仍保持未锁', g.my_seat_confirmed is False)

g = mk(True)
gd = base_round(); gd['ju'] = 2
g.process_message(gd)
chk('R5 非东1局（ju=2）不释放', g.my_seat_confirmed is True)

print('done fails=%d' % len(FAILS), FAILS)
sys.exit(1 if FAILS else 0)
