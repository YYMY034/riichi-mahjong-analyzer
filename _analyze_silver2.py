import json, os, glob
from collections import Counter, defaultdict

mjai_dir = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs\mjai"
mjson_files = sorted(glob.glob(os.path.join(mjai_dir, "*.mjson")))

# Per-game detail
game_details = []
my_riichi_wins = 0
my_riichi_dealins = 0
my_riichi_ryukai = 0
my_riichi_opp_win = 0

deal_in_tiles = []
deal_in_after_riichi = []

# Analyze when I deal in: what shanten was I?
# Check if deal-in tile was tsumogiri or tedashi
deal_in_tsumogiri = 0
deal_in_tedashi = 0

# Track riichi -> outcome
for mf in mjson_files:
    try:
        with open(mf, "r", encoding="utf-8") as f:
            events = [json.loads(line) for line in f if line.strip()]
    except:
        continue
    
    meta_f = mf.replace(".mjson", ".meta.json")
    my_pos = 3
    if os.path.exists(meta_f):
        try:
            with open(meta_f, "r", encoding="utf-8") as f:
                meta = json.load(f)
            my_pos = meta.get("my_mjai_pos", 3)
        except:
            pass
    
    my_riichi_in_kyoku = False
    opp_riichi_pos = None
    last_dahai = None
    
    for i, ev in enumerate(events):
        t = ev.get("type", "")
        
        if t == "reach":
            actor = ev.get("actor")
            if actor == my_pos:
                my_riichi_in_kyoku = True
            else:
                opp_riichi_pos = actor
        
        elif t == "dahai":
            last_dahai = ev
        
        elif t == "hora":
            actor = ev.get("actor")
            target = ev.get("target", actor)
            if actor != my_pos and target == my_pos:
                # I dealt in
                # Find the dahai that caused this
                deal_tile = ev.get("pai", "?")
                deal_in_tiles.append(deal_tile)
                if last_dahai and last_dahai.get("actor") == my_pos:
                    if last_dahai.get("tsumogiri"):
                        deal_in_tsumogiri += 1
                    else:
                        deal_in_tedashi += 1
                if opp_riichi_pos is not None:
                    deal_in_after_riichi.append(deal_tile)
            
            if my_riichi_in_kyoku:
                if actor == my_pos:
                    my_riichi_wins += 1
                else:
                    my_riichi_opp_win += 1

print("=== riichi outcome ===")
print(f"my_riichi_total: {163}")
print(f"my_riichi_wins: {my_riichi_wins}  ({my_riichi_wins/163*100:.1f}%)")
print(f"my_riichi_opp_win: {my_riichi_opp_win}  ({my_riichi_opp_win/163*100:.1f}%)")
print(f"my_riichi_other: {163 - my_riichi_wins - my_riichi_opp_win}")

print(f"\n=== deal-in analysis ===")
print(f"deal_in_tsumogiri: {deal_in_tsumogiri}")
print(f"deal_in_tedashi: {deal_in_tedashi}")
print(f"deal_in_vs_riichi: {len(deal_in_after_riichi)}")

# Tile type analysis
tile_types = Counter()
for t in deal_in_tiles:
    if t.endswith("m"):
        tile_types["man"] += 1
    elif t.endswith("p"):
        tile_types["pin"] += 1
    elif t.endswith("s"):
        tile_types["sou"] += 1
    else:
        tile_types["ji"] += 1
print(f"\ndeal_in_tile_types: {dict(tile_types)}")

# Check auto_debug logs for defense/fold triggers
log_dir = r"C:\Users\YYMY\Documents\Catpaw\Catpaw实际麻将\logs"
fold_count = 0
warn_count = 0
riichi_block_count = 0
meld_skip_count = 0

for lf in sorted(glob.glob(os.path.join(log_dir, "auto_debug_*.log"))):
    try:
        with open(lf, "r", encoding="utf-8") as f:
            for line in f:
                if "FOLD" in line and ("folding" in line.lower() or "fold_mode" in line.lower()):
                    fold_count += 1
                if "WARN_TP" in line or "warn_tp" in line.lower():
                    warn_count += 1
                if "riichi_block" in line.lower() or "not_riichi" in line.lower():
                    riichi_block_count += 1
                if "meld_skip" in line.lower() or "skip_meld" in line.lower():
                    meld_skip_count += 1
    except:
        continue

print(f"\n=== defense triggers (from auto_debug logs) ===")
print(f"fold_events: {fold_count}")
print(f"warn_events: {warn_count}")
print(f"riichi_blocks: {riichi_block_count}")
print(f"meld_skips: {meld_skip_count}")
