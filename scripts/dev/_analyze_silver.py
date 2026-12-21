import json, os, glob
from collections import Counter

mjai_dir = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\mjai"
mjson_files = sorted(glob.glob(os.path.join(mjai_dir, "*.mjson")))
print(f"found {len(mjson_files)} mjson files")

total_games = 0
my_wins = 0
my_dealins = 0
opp_wins = 0
my_riichi = 0
opp_riichi = 0
my_pon = 0
my_chi = 0
my_kan = 0
deal_in_vs_riichi = 0
deal_in_vs_no_riichi = 0
riichi_when_my_riichi = 0
ryukai_count = 0

for mf in mjson_files:
    try:
        with open(mf, "r", encoding="utf-8") as f:
            events = [json.loads(line) for line in f if line.strip()]
    except:
        continue
    
    meta_f = mf.replace(".mjson", ".meta.json")
    my_pos = None
    if os.path.exists(meta_f):
        try:
            with open(meta_f, "r", encoding="utf-8") as f:
                meta = json.load(f)
            my_pos = meta.get("my_mjai_pos")
        except:
            pass
    if my_pos is None:
        my_pos = 3
    
    total_games += 1
    opp_riichi_in_kyoku = False
    my_riichi_in_kyoku = False
    
    for ev in events:
        t = ev.get("type", "")
        if t == "reach":
            actor = ev.get("actor")
            if actor == my_pos:
                my_riichi += 1
                my_riichi_in_kyoku = True
            else:
                opp_riichi += 1
                opp_riichi_in_kyoku = True
        elif t == "hora":
            actor = ev.get("actor")
            target = ev.get("target", actor)
            if actor == my_pos:
                my_wins += 1
            else:
                opp_wins += 1
                if target == my_pos:
                    my_dealins += 1
                    if opp_riichi_in_kyoku:
                        deal_in_vs_riichi += 1
                    else:
                        deal_in_vs_no_riichi += 1
        elif t == "ryukai":
            ryukai_count += 1
        elif t in ("pon", "chi", "kakan", "ankan", "daiminkan"):
            actor = ev.get("actor")
            if actor == my_pos:
                if t == "pon": my_pon += 1
                elif t == "chi": my_chi += 1
                else: my_kan += 1
    
    if my_riichi_in_kyoku and opp_riichi_in_kyoku:
        riichi_when_my_riichi += 1

print(f"\n=== stats ===")
print(f"total_games: {total_games}")
print(f"my_wins: {my_wins}  ({my_wins/total_games*100:.1f}%)")
print(f"my_dealins: {my_dealins}  ({my_dealins/total_games*100:.1f}%)")
print(f"opp_wins: {opp_wins}  ({opp_wins/total_games*100:.1f}%)")
print(f"ryukai: {ryukai_count}  ({ryukai_count/total_games*100:.1f}%)")
print(f"my_riichi: {my_riichi}  ({my_riichi/total_games*100:.1f}%)")
print(f"opp_riichi: {opp_riichi}  ({opp_riichi/total_games*100:.1f}%)")
print(f"my_pon: {my_pon}")
print(f"my_chi: {my_chi}")
print(f"my_kan: {my_kan}")
print(f"deal_in_vs_riichi: {deal_in_vs_riichi}  ({deal_in_vs_riichi/max(my_dealins,1)*100:.1f}%)")
print(f"deal_in_vs_no_riichi: {deal_in_vs_no_riichi}  ({deal_in_vs_no_riichi/max(my_dealins,1)*100:.1f}%)")
print(f"both_riichi: {riichi_when_my_riichi}")
