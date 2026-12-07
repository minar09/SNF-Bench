#!/usr/bin/env python3
"""Chunked MMAudio sound for one 240 s seed-17 cohort rollout (2026-12-03).

Video-to-audio: the picture is fixed, MMAudio large_44k_v2 (8 s training length) makes the sound in
windows conditioned on that window's frames and the scene prompt. Two versions per rollout:

  hard   windows at 0, 8, ..., 232 s, placed end to end (seams at every 8 s: a known stride)
  xfade  windows at 0, 7, ..., 231 s and a last one at 232 s, joined by 1 s equal-power crossfades

Frames: MMAudio's own reader is called once from t = 0 over the whole file (8 fps CLIP and 25 fps
Synchformer streams on the global clock), then sliced per window; calling it with a start time > 0
repeats frames at each window start. Window starts are whole seconds, so window w uses CLIP frames
[8s, 8s+64) and sync frames [25s, 25s+200); the end is padded with the last frame. Each window is
trimmed to 352,800 samples (MMAudio rounds up by 480) and the result to the video's own length
round(frames * 44100 / 16). Seed 42 + window index. Weights CC-BY-NC 4.0; CLIP encoder research-only.

Runs in a Python 3.11 venv with MMAudio installed ($MMAUDIO_REPO):
    python snfbench/sound/gen_mmaudio_chunked.py --track t2v --model causvid --scene cf01 --gpu 2
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import time

RELEASE = Path(__file__).resolve().parents[2]   # this release checkout
import sys as _sys  # noqa: E402
_sys.path.insert(0, str(RELEASE))
from snfbench import paths as _P  # noqa: E402  (also puts snfbench/{picture,sound,vbench} on sys.path)
ROOT = _P.DATA_ROOT   # data root ($SNF_DATA_ROOT): relative paths in manifests and records resolve here
STAGE = ROOT / 'work/seed17'
OUT = ROOT / 'work/audio/generated'
REPO = Path(_P.env_str('MMAUDIO_REPO', 'MMAudio'))
SR, WIN_S, FPS = 44100, 8, 16
CLIP_FPS, SYNC_FPS = 8, 25


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(4 << 20), b''):
            h.update(b)
    return h.hexdigest()


def starts(variant, last):
    if variant == 'hard':
        return list(range(0, last + 1, WIN_S))
    s = list(range(0, last, WIN_S - 1))
    return s + [last] if s[-1] != last else s


def main():
    a = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    a.add_argument('--track', required=True, choices=('t2v', 'i2v'))
    a.add_argument('--model', required=True)
    a.add_argument('--scene', required=True)
    a.add_argument('--gpu', required=True, type=int, choices=(2, 3))
    a.add_argument('--variants', default='hard,xfade')
    args = a.parse_args()
    os.environ.update(CUDA_VISIBLE_DEVICES=str(args.gpu), HF_HOME=str(REPO / '.hf'), HF_HUB_OFFLINE='1')
    import numpy as np
    import soundfile as sf
    import torch
    from mmaudio.data.av_utils import read_frames
    from mmaudio.eval_utils import all_model_cfg, generate
    from mmaudio.model.flow_matching import FlowMatching
    from mmaudio.model.networks import get_my_mmaudio
    from mmaudio.model.utils.features_utils import FeaturesUtils
    from torchvision.transforms import v2
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True

    run_dir = STAGE / 'videos/journal_matched_2026_11_10' / args.track / args.model / args.scene / '240s'
    run = json.loads((run_dir / 'RUN.final.json').read_text())
    video = run_dir / run['outputs'][0]['name']
    if sha(video) != run['outputs'][0]['sha256']:
        raise SystemExit(f'{video}: sha256 differs from RUN.final.json')
    prompt = re.sub(r'\s*\[\d+s\]\s*$', '', run['prompt']).strip()
    out = OUT / args.track / f'{args.model}__{args.scene}'
    if (out / 'GEN.json').exists():
        raise SystemExit(f'{out}/GEN.json exists')
    # `out` is created only after the models are on the GPU: an out-of-memory error at load (a shared
    # GPU filled up after the queue's check) leaves no output folder, so the queue releases and retries.

    t0 = time.time()
    (clip_raw, sync_raw), _, fps = read_frames(video, list_of_fps=[CLIP_FPS, SYNC_FPS], start_sec=0,
                                               end_sec=10 ** 6, need_all_frames=False)
    import av
    with av.open(str(video)) as c:
        n_frames = sum(1 for _ in c.decode(video=0))
    clip_tf = v2.Compose([v2.Resize((384, 384), interpolation=v2.InterpolationMode.BICUBIC), v2.ToImage(),
                          v2.ToDtype(torch.float32, scale=True)])
    sync_tf = v2.Compose([v2.Resize(224, interpolation=v2.InterpolationMode.BICUBIC), v2.CenterCrop(224), v2.ToImage(),
                          v2.ToDtype(torch.float32, scale=True), v2.Normalize(mean=[0.5] * 3, std=[0.5] * 3)])
    clip_all = clip_tf(torch.from_numpy(clip_raw).permute(0, 3, 1, 2))
    sync_all = sync_tf(torch.from_numpy(sync_raw).permute(0, 3, 1, 2))
    t_read = time.time() - t0
    total = int(round(n_frames * SR / FPS))
    last = int(np.ceil(n_frames / FPS)) - WIN_S                  # last start: windows reach the end (frames padded)

    def window(s, n, fps_w, stream):
        idx = np.minimum(np.arange(s * fps_w, s * fps_w + n), len(stream) - 1)
        return stream[idx]

    cfg = all_model_cfg['large_44k_v2']
    seq = cfg.seq_cfg
    seq.duration = float(WIN_S)
    device, dtype = 'cuda', torch.bfloat16
    t0 = time.time()
    net = get_my_mmaudio(cfg.model_name).to(device, dtype).eval()
    net.load_weights(torch.load(REPO / cfg.model_path, map_location='cpu', weights_only=True))
    feats = FeaturesUtils(tod_vae_ckpt=str(REPO / cfg.vae_path), synchformer_ckpt=str(REPO / cfg.synchformer_ckpt),
                          enable_conditions=True, mode=cfg.mode, bigvgan_vocoder_ckpt=None,
                          need_vae_encoder=False).to(device, dtype).eval()
    net.update_seq_lengths(seq.latent_seq_len, seq.clip_seq_len, seq.sync_seq_len)
    t_load = time.time() - t0
    out.mkdir(parents=True, exist_ok=True)

    gen_s = []
    report = dict(status='complete', role='chunked video-to-audio on the seed-17 cohort; development data',
                  track=args.track, model=args.model, scene=args.scene, video=str(video.relative_to(ROOT)),
                  video_sha256=run['outputs'][0]['sha256'], video_frames=n_frames, prompt=prompt, negative_prompt='',
                  mmaudio=dict(variant='large_44k_v2', repo=str(REPO), steps=25, cfg_strength=4.5, dtype='bfloat16',
                               weights_licence='CC-BY-NC 4.0', clip_licence='apple-amlr (research only)'),
                  sample_rate=SR, samples=total, generator=str(Path(__file__).resolve().relative_to(RELEASE)),
                  generator_sha256=sha(__file__), variants={})
    with torch.inference_mode():
        for variant in args.variants.split(','):
            ss = starts(variant, last)
            pieces = []
            for w, s in enumerate(ss):
                rng = torch.Generator(device=device).manual_seed(42 + w)
                fm = FlowMatching(min_sigma=0, inference_mode='euler', num_steps=25)
                t1 = time.time()
                audio = generate(window(s, CLIP_FPS * WIN_S, CLIP_FPS, clip_all)[None],
                                 window(s, SYNC_FPS * WIN_S, SYNC_FPS, sync_all)[None], [prompt],
                                 negative_text=[''], feature_utils=feats, net=net, fm=fm, rng=rng,
                                 cfg_strength=4.5)
                torch.cuda.synchronize()
                gen_s.append(time.time() - t1)
                pieces.append(audio.float().cpu()[0, 0, :SR * WIN_S].numpy())
            y = np.zeros(total, np.float32)
            if variant == 'hard':
                for s, p in zip(ss, pieces):
                    a0 = s * SR
                    y[a0:a0 + len(p)] = p[:max(0, min(len(p), total - a0))]
            else:
                fade = SR                                        # 1 s equal-power crossfade
                u = np.arange(fade) / fade
                g_out, g_in = np.cos(np.pi / 2 * u), np.sin(np.pi / 2 * u)
                y[:len(pieces[0])] = pieces[0][:total]
                for k in range(1, len(ss)):
                    a0, p = ss[k] * SR, pieces[k]
                    prev_end = ss[k - 1] * SR + len(pieces[k - 1])
                    ov = prev_end - a0                           # overlap with the previous window
                    if ov <= 0:
                        raise RuntimeError('windows do not overlap')
                    f0 = prev_end - fade                         # crossfade over the last second of the previous window
                    seg = np.arange(f0, prev_end)
                    keep = y[seg].copy()
                    end = min(a0 + len(p), total)
                    y[f0:end] = p[f0 - a0:end - a0]              # the new window takes over only from f0
                    y[seg] = g_out * keep + g_in * p[seg - a0]
            y = y[:total]
            wav = out / f'{variant}.wav'
            sf.write(wav, y, SR, subtype='FLOAT')
            report['variants'][variant] = dict(wav=str(wav.relative_to(ROOT)), wav_sha256=sha(wav), window_starts_s=ss,
                                               seeds=[42 + w for w in range(len(ss))], window_s=WIN_S,
                                               join='end to end (hard cuts every 8 s)' if variant == 'hard'
                                               else '1 s equal-power crossfade over the end of the previous window',
                                               peak=float(np.abs(y).max()), rms=float(np.sqrt(np.mean(y ** 2))))
    report.update(time_read_s=round(t_read, 1), time_load_s=round(t_load, 1), time_generate_s=round(sum(gen_s), 1),
                  windows=len(gen_s), max_memory_allocated_gib=torch.cuda.max_memory_allocated() / 2 ** 30,
                  torch=torch.__version__, gpu=args.gpu)
    (out / 'GEN.json').write_text(json.dumps(report, indent=1) + '\n')
    print(json.dumps({k: report[k] for k in ('track', 'model', 'scene', 'windows', 'time_generate_s')}))


if __name__ == '__main__':
    main()
