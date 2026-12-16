#!/usr/bin/env python3
# align-subs-words.py — Frame-accurate subtitle timing: matches each subtitle line's OWN WORDS to the moment they are
# spoken (CTC forced alignment, wav2vec2 English), and starts the line there. Order never changes; lines the model
# can't place confidently keep their time, moved by the same amount as their placed neighbours.
#
# Usage: PY=~/Documents/"Claude Code"/Automatic-subtitle-sync/.venv/bin/python
#        $PY scripts/align-subs-words.py <voice-or-film-audio> <in.srt> <out.srt>
#   <in.srt> must already be roughly in place (within ~3 s): run measure-sub-offset.py --fix first if it drifts.
#   Best input audio: the Demucs voice track (Automatic-subtitle-sync/work/<film>/vocals16k.flac, isolate.py).
# Requires: torch + torchaudio (forced_align, WAV2VEC2_ASR_BASE_960H, 368 MB in ~/.cache/torch/hub/checkpoints,
#           downloaded 2026-12-16), soundfile, numpy. English dialogue only.
#
# How: emissions for the whole film once (30 s chunks), then groups of nearby lines are aligned inside a window
# around their rough time. A "star" token between lines and at the edges absorbs speech that has no subtitle.
# Gotchas:
# - Star column = log-prob 0 (as in torchaudio's MMS tutorial): letters must still be emitted in order, so they land
#   where they are most likely, i.e. where the words are actually said.
# - A placement that moves a line > 0.8 s differently from its 10 placed neighbours is wrong words (They Live
#   66:00, 66:21 went 2-3 s early): such lines move with their neighbours instead.
# - Lines with no usable letters (numbers, "♪", "[sighs]") keep their rough time (moved with their neighbours).
import re, sys
import numpy as np
import soundfile as sf
import torch
import torchaudio
import torchaudio.functional as F

PAD, GROUP_GAP, MAX_GROUP, MIN_CONF, MAX_MOVE = 3.0, 1.5, 6, 0.30, 3.0
GAP_FRAMES = 2 / 23.976          # leave 2 frames between consecutive lines


def parse(p):
    out = []
    for blk in re.split(r"\n\s*\n", open(p, encoding="utf-8", errors="replace").read().replace("\r", "").strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", blk)
        if m:
            g = [int(x) for x in m.groups()]
            out.append([g[0]*3600+g[1]*60+g[2]+g[3]/1000, g[4]*3600+g[5]*60+g[6]+g[7]/1000, blk[m.end():].strip("\n")])
    return out


def ts(t):
    ms = int(round(max(0.0, t) * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def letters(text, dictionary):
    t = re.sub(r"<[^>]+>|\{[^}]+\}|\[[^\]]*\]|\([^)]*\)|♪", " ", text)
    t = re.sub(r"^\s*-\s*|\n\s*-\s*", " ", t).upper().replace("’", "'")
    words = [re.sub(r"[^A-Z']", "", w) for w in t.split()]
    words = [w.strip("'") for w in words if re.search(r"[A-Z]", w)]
    toks = []
    for w in words:
        if toks:
            toks.append(dictionary["|"])
        toks += [dictionary[c] for c in w if c in dictionary]
    return toks


def emissions(audio_path):
    bundle = torchaudio.pipelines.WAV2VEC2_ASR_BASE_960H
    model = bundle.get_model().eval()
    wav, sr = sf.read(audio_path, dtype="float32")
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    if sr != bundle.sample_rate:
        wav = torchaudio.functional.resample(torch.from_numpy(wav), sr, bundle.sample_rate).numpy()
        sr = bundle.sample_rate
    chunk, ctx = 30 * sr, 1 * sr
    outs, fps = [], None
    with torch.inference_mode():
        for s in range(0, len(wav), chunk):
            a, b = max(0, s - ctx), min(len(wav), s + chunk + ctx)
            em, _ = model(torch.from_numpy(wav[a:b]).unsqueeze(0))
            em = torch.log_softmax(em[0], dim=-1)
            fps = em.shape[0] / ((b - a) / sr)
            lo = int(round((s - a) / sr * fps))
            hi = lo + int(round((min(len(wav), s + chunk) - s) / sr * fps))
            outs.append(em[lo:hi])
    em = torch.cat(outs)
    return em, em.shape[0] / (len(wav) / sr), {c: i for i, c in enumerate(bundle.get_labels())}


def align_group(em, fps, group, dic):
    star = em.shape[1]
    w0 = max(0.0, group[0][0] - PAD)
    w1 = min(em.shape[0] / fps, group[-1][1] + PAD)
    f0, f1 = int(w0 * fps), int(w1 * fps)
    seg = torch.cat([em[f0:f1], torch.zeros(f1 - f0, 1)], dim=1)
    tgt, spans = [star], []
    for line in group:
        tk = letters(line[2], dic)
        if tk:
            spans.append((len(tgt), len(tgt) + len(tk)))
            tgt += tk + [star]
        else:
            spans.append(None)
    if len(tgt) == 1 or len(tgt) * 1.0 > seg.shape[0]:
        return [None] * len(group)
    ali, scores = F.forced_align(seg.unsqueeze(0), torch.tensor([tgt], dtype=torch.int32), blank=0)
    spans_tok = F.merge_tokens(ali[0], scores[0].exp())          # one span per target token, in order
    if len(spans_tok) != len(tgt):
        return [None] * len(group)
    res = []
    for sp in spans:
        if sp is None:
            res.append(None)
            continue
        ts_ = spans_tok[sp[0]:sp[1]]
        conf = float(np.mean([t.score for t in ts_]))
        res.append((w0 + ts_[0].start / fps, w0 + ts_[-1].end / fps, conf))
    return res


def main():
    audio, src, dst = sys.argv[1:4]
    subs = parse(src)
    em, fps, dic = emissions(audio)
    print("emissions: %d frames (%.1f fps)" % (em.shape[0], fps), flush=True)
    groups, cur = [], []
    for line in subs:
        if cur and (line[0] - cur[-1][1] > GROUP_GAP or len(cur) >= MAX_GROUP):
            groups.append(cur)
            cur = []
        cur.append(line)
    if cur:
        groups.append(cur)
    found = []
    for g in groups:
        found += align_group(em, fps, g, dic)
    # accept confident placements that don't move a line too far
    delta = [None] * len(subs)
    for i, (line, f) in enumerate(zip(subs, found)):
        if f and f[2] >= MIN_CONF and abs(f[0] - line[0]) <= MAX_MOVE:
            delta[i] = f[0] - line[0]
    ok = [i for i, d in enumerate(delta) if d is not None]
    # a line whose move disagrees with its placed neighbours by > 0.8 s latched onto the wrong words: drop it
    bad = []
    for n, i in enumerate(ok):
        near = [delta[k] for k in ok[max(0, n-5):n] + ok[n+1:n+6]]
        if near and abs(delta[i] - float(np.median(near))) > 0.8:
            bad.append(i)
    for i in bad:
        delta[i] = None
    ok = [i for i in ok if i not in set(bad)]
    print("rejected %d placements that disagreed with their neighbours" % len(bad))
    print("placed %d of %d lines by their words; median move %+.2f s" % (
        len(ok), len(subs), float(np.median([delta[i] for i in ok])) if ok else 0.0), flush=True)
    # unplaced lines: move with the median of their nearest placed neighbours
    for i in range(len(subs)):
        if delta[i] is None:
            near = sorted(ok, key=lambda k: abs(k - i))[:4]
            delta[i] = float(np.median([delta[k] for k in near])) if near else 0.0
    out = []
    for i, (a, b, body) in enumerate(subs):
        out.append([a + delta[i], b + delta[i], body])
    # keep order, no overlaps, readable minimum
    for i in range(1, len(out)):
        if out[i][0] < out[i-1][0] + 0.2:
            out[i][0] = out[i-1][0] + 0.2
    for i in range(len(out) - 1):                       # never overlap: the next line's start wins over length
        out[i][1] = max(out[i][1], out[i][0] + 0.5)
        out[i][1] = min(out[i][1], out[i+1][0] - GAP_FRAMES)
    with open(dst, "w", encoding="utf-8") as f:
        for n, (a, b, body) in enumerate(out, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (n, ts(a), ts(b), body))
    print("wrote", dst)


if __name__ == "__main__":
    main()
