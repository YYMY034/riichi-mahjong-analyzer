import json
import os
import random
import sys
import zlib

import numpy as np
import torch
from torch.utils.data import IterableDataset

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
for _p in (os.path.join(C.MORTAL, 'lab', 'arena'), os.path.join(C.MORTAL, 'vendored'), C.MORTAL):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from libriichi.state import PlayerState


class OppDataset(IterableDataset):
    def __init__(self, split, entries, shuffle_seed=0, include_meta=False):
        super().__init__()
        self.split = split
        self.entries = list(entries)
        self.seed = int(shuffle_seed)
        self.include_meta = bool(include_meta)
        self.src_dir = C.VAL_DIR if split == 'val' else C.TRAIN_DIR
        self.lab_dir = os.path.join(C.CACHE, 'labels_val' if split == 'val' else 'labels_train')

    def __iter__(self):
        info = torch.utils.data.get_worker_info()
        wid = info.id if info is not None else 0
        nw = info.num_workers if info is not None else 1
        for gi in range(wid, len(self.entries), nw):
            e = self.entries[gi]
            uuid = e['uuid']
            lp = os.path.join(self.lab_dir, uuid + '.npz')
            if not os.path.isfile(lp):
                continue
            try:
                lab = np.load(lp)
                n = int(lab['event_idx'].shape[0])
                gp = os.path.join(self.src_dir, uuid + '.jsonl')
                with open(gp, 'rt', encoding='utf-8') as f:
                    lines = [x.strip() for x in f if x.strip()]
                evs = [json.loads(x) for x in lines]
                pos = {int(v): k for k, v in enumerate(lab['event_idx'])}
                states = [PlayerState(p) for p in range(4)]
                obs_list = []
                idx_list = []
                for i, ev in enumerate(evs):
                    j = pos.get(i)
                    if j is not None:
                        t = ev.get('type')
                        if t == 'dahai':
                            actor = int(ev.get('actor', -1))
                            if 0 <= actor < 4 and states[actor].last_cans.can_discard:
                                o, _ = states[actor].encode_obs(4, False)
                                obs_list.append(o)
                                idx_list.append(j)
                    js = lines[i]
                    for st in states:
                        st.update(js)
                if len(obs_list) != n:
                    continue
            except BaseException:
                continue
            pairs = list(zip(obs_list, idx_list))
            if self.split == 'train':
                rng = random.Random(self.seed ^ zlib.crc32(uuid.encode('utf-8')))
                rng.shuffle(pairs)
            for o, j in pairs:
                item = {
                    'obs': o,
                    'event_idx': int(lab['event_idx'][j]),
                    'y_wait': lab['y_wait'][j],
                    'y_tenpai': lab['y_tenpai'][j],
                    'y_hand': lab['y_hand'][j],
                    'y_val': lab['y_val'][j],
                    'wait_mask': lab['wait_mask'][j],
                }
                if self.include_meta:
                    item['y_ron'] = lab['y_ron'][j]
                    item['opp_riichi'] = lab['opp_riichi'][j]
                    item['opp_open'] = lab['opp_open'][j]
                    item['opp_menzen'] = lab['opp_menzen'][j]
                    item['opp_furiten'] = lab['opp_furiten'][j]
                    item['game_fold'] = int(zlib.crc32(uuid.encode('utf-8')) & 1)
                yield item
