import argparse
import json
import os
import sys

import torch

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import common as C
from model_oppnet import OppNet
from evaluate import evaluate_model


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ckpt', default=os.path.join(C.ROOT, '.workbuddy', 'mortal',
                                                   'checkpoints', 'oppnet', 'oppnet_best.pth'))
    ap.add_argument('--out', default=os.path.join(C.HERE, 'oppnet_val_metrics.json'))
    ap.add_argument('--workers', type=int, default=4)
    args = ap.parse_args()
    dev = torch.device('cuda')
    model = OppNet().to(dev)
    ck = torch.load(args.ckpt, map_location='cpu', weights_only=True)
    model.load_trainable_state_dict(ck['state_dict'])
    metrics = evaluate_model(model, device=dev, workers=args.workers, batch_size=256, calibrate=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(metrics, f, ensure_ascii=False, indent=1)
    temps = metrics.get('temperatures') or {}
    ck['calibration'] = {
        'wait_temp': float(temps.get('wait_temp', 1.0)),
        'tenpai_temp': float(temps.get('tenpai_temp', 1.0)),
        'wait_temp_fold0': temps.get('wait_temp_fold0'),
        'wait_temp_fold1': temps.get('wait_temp_fold1'),
        'tenpai_temp_fold0': temps.get('tenpai_temp_fold0'),
        'tenpai_temp_fold1': temps.get('tenpai_temp_fold1'),
        'tenpai_by_cat': temps.get('tenpai_by_cat'),
    }
    ck['final_val_metrics'] = metrics
    tmp = args.ckpt + '.tmp'
    torch.save(ck, tmp)
    os.replace(tmp, args.ckpt)
    print('saved', args.out, 'ckpt updated with calibration', ck['calibration'])


if __name__ == '__main__':
    main()
