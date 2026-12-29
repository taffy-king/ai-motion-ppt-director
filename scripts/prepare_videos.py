#!/usr/bin/env python3
"""Universal video trimmer, visual auto-matcher & normalizer for AI Motion PPT transitions.

Supports BOTH standard naming (KF1..KFn + T1..Tm) AND completely arbitrary/unnumbered
downloads (e.g. 'Download (1).mp4', 'image_20261225.png') via automatic OpenCV first/last-frame
visual similarity matching + directed relay-graph topology inference.

Trims dead frozen intro/tail frames without speeding up motion, optional
bidirectional DIS optical-flow smoothing for 12fps-on-twos anime renders,
re-encodes clean 1080p muted H.264 Main (zero B-frame, 1s GOP, native FPS by default),
and writes clips_meta.json + keyframes_map.json + qa_videos_grid.jpg.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np


_FFMPEG_BIN = None


def resolve_ffmpeg() -> str:
    """Find ffmpeg executable: prefer system PATH, automatically fall back to bundled imageio-ffmpeg."""
    global _FFMPEG_BIN
    if _FFMPEG_BIN:
        return _FFMPEG_BIN
    sys_bin = shutil.which("ffmpeg")
    if sys_bin:
        _FFMPEG_BIN = sys_bin
        return _FFMPEG_BIN
    try:
        import imageio_ffmpeg
        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and os.path.isfile(bundled):
            _FFMPEG_BIN = bundled
            return _FFMPEG_BIN
    except Exception:
        pass
    raise FileNotFoundError(
        "ffmpeg not found in PATH and 'imageio-ffmpeg' is not installed. "
        "Install all dependencies with: pip install -r requirements.txt "
        "(or: pip install imageio-ffmpeg -i https://pypi.tuna.tsinghua.edu.cn/simple)"
    )


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}
IGNORED_PREFIXES = ("qa_", "preview_", ".", "_")


def _is_candidate_asset(f: Path) -> bool:
    return f.is_file() and not f.name.lower().startswith(IGNORED_PREFIXES)


def discover_assets(assets_dir: str):
    """Discover explicit keyframes (KF1..KFn / 图1 / 01_xxx) and videos (T1..Tm / V1 / 视频1),
    plus return complete lists of all candidate image & video files for visual auto-matching."""
    p = Path(assets_dir)
    kfs = {}
    vids = {}
    all_imgs = []
    all_vids = []
    for f in sorted(p.iterdir()):
        if not _is_candidate_asset(f):
            continue
        ext = f.suffix.lower()
        stem = f.stem
        abs_p = str(f.resolve())
        if ext in IMAGE_EXTS:
            all_imgs.append(abs_p)
            # Only treat 1-2 digit indices (1..30) as explicit KF numbers; never match dates like 20261225!
            m = re.match(r"^(?:KF|kf|图)0*(\d{1,2})(?:[^0-9]|$)", stem) or re.match(r"^0*(\d{1,2})(?:[_ -]|$)", stem)
            if m and 1 <= int(m.group(1)) <= 30:
                kfs[f"KF{int(m.group(1))}"] = abs_p
            kfs[f.name] = abs_p
            kfs[stem] = abs_p
        elif ext in VIDEO_EXTS:
            all_vids.append(abs_p)
            m = re.match(r"^(?:T|t|V|v|视频)0*(\d{1,2})(?:[^0-9]|$)", stem) or re.match(r"^0*(\d{1,2})(?:[_ -]|$)", stem)
            if m and 1 <= int(m.group(1)) <= 30:
                vids[f"T{int(m.group(1))}"] = abs_p
    return kfs, vids, all_imgs, all_vids


def build_default_pairs(kfs: dict, vids: dict):
    """Infer standard relay chain if pairs.json is not provided."""
    t_keys = sorted(vids.keys(), key=lambda s: int(re.sub(r"\D", "", s) or "0"))
    kf_nums = sorted({int(k[2:]) for k in kfs if re.match(r"^KF\d+$", k)})
    pairs = {}
    if len(t_keys) == 6 and len(kf_nums) >= 6:
        # Standard 15-slide 6-KF / 6-video closed relay chain
        chain = [
            ("T1", "KF1", "KF2"),
            ("T2", "KF2", "KF3"),
            ("T3", "KF3", "KF4"),
            ("T4", "KF4", "KF5"),
            ("T5", "KF5", "KF3"),
            ("T6", "KF5", "KF6"),
        ]
        for tk, k1, k2 in chain:
            if tk in vids and k1 in kfs and k2 in kfs:
                pairs[tk] = (vids[tk], kfs[k1], kfs[k2], k1, k2)
        return pairs

    # Linear relay fallback: T_i connects KF_i -> KF_{i+1}
    for tk in t_keys:
        idx = int(re.sub(r"\D", "", tk))
        k1, k2 = f"KF{idx}", f"KF{idx + 1}"
        if k1 in kfs and k2 in kfs:
            pairs[tk] = (vids[tk], kfs[k1], kfs[k2], k1, k2)
    return pairs


def _sample_video_ends(vp: str):
    """Return small (160x90 float32) frames sampled from the first ~0.5s and last ~0.5s of a video."""
    cap = cv2.VideoCapture(vp)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    frs = []
    # Read sequentially for short clips (<= 240 frames) to avoid inaccurate seek on some MP4s
    if 0 < total <= 260:
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            frs.append(cv2.resize(fr, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32))
        cap.release()
        if not frs:
            return [], []
        n = len(frs)
        span = max(2, min(n - 1, int(round(fps * 0.50))))
        s_idx = sorted({min(n - 1, int(round(i * span / 4.0))) for i in range(5)})
        e_idx = sorted({max(0, n - 1 - int(round(i * span / 4.0))) for i in range(5)})
        return [frs[i] for i in s_idx], [frs[i] for i in e_idx]

    # Longer clip fallback: read head and seek tail
    head = []
    for _ in range(min(18, max(5, int(round(fps * 0.55))))):
        ok, fr = cap.read()
        if not ok:
            break
        head.append(cv2.resize(fr, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32))
    tail = []
    if total > 20:
        cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, total - max(12, int(round(fps * 0.55)))))
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            tail.append(cv2.resize(fr, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32))
    cap.release()
    return head[:: max(1, len(head) // 5)][:5], tail[:: max(1, len(tail) // 5)][-5:]


def _quick_pair_mae(vp: str, k1_p: str, k2_p: str):
    head, tail = _sample_video_ends(vp)
    if not head or not tail:
        return 999.0, 999.0
    ks, ke = img_small(k1_p), img_small(k2_p)
    ms = min(float(np.mean(np.abs(fr - ks))) for fr in head)
    me = min(float(np.mean(np.abs(fr - ke))) for fr in tail)
    return ms, me


def visual_auto_match(all_imgs: list, all_vids: list):
    """Automatically match arbitrary/unnumbered videos & keyframe images by visual first/last-frame
    pixel similarity, then infer exact KF1..KFn & T1..Tm order from the directed relay graph!"""
    if not all_imgs or not all_vids:
        return {}, {}

    img_vecs = {}
    for ip in all_imgs:
        try:
            img_vecs[ip] = img_small(ip)
        except Exception:
            continue
    if not img_vecs:
        return {}, {}

    # 1. Match every video's start & end frames against all candidate images
    raw_edges = {}  # (start_img, end_img) -> (combined_mae, vp, s_mae, e_mae)
    for vp in all_vids:
        head, tail = _sample_video_ends(vp)
        if not head or not tail:
            continue
        start_scores = sorted(
            ((min(float(np.mean(np.abs(fr - vec))) for fr in head), ip) for ip, vec in img_vecs.items()),
            key=lambda x: x[0],
        )
        end_scores = sorted(
            ((min(float(np.mean(np.abs(fr - vec))) for fr in tail), ip) for ip, vec in img_vecs.items()),
            key=lambda x: x[0],
        )
        s_mae, s_img = start_scores[0]
        e_mae, e_img = end_scores[0]
        # Avoid self-loop if a runner-up image is also close
        if s_img == e_img and len(end_scores) > 1:
            if end_scores[1][0] <= start_scores[1][0]:
                e_mae, e_img = end_scores[1]
            else:
                s_mae, s_img = start_scores[1]
        if s_mae > 32.0 or e_mae > 32.0:
            print(f"[AUTO-MATCH WARN] Weak match for {os.path.basename(vp)}: "
                  f"{os.path.basename(s_img)}({s_mae:.1f}) -> {os.path.basename(e_img)}({e_mae:.1f})")
        key = (s_img, e_img)
        comb = s_mae + e_mae
        if key not in raw_edges:
            raw_edges[key] = (comb, vp, s_mae, e_mae)
        else:
            old_comb, old_vp, _, _ = raw_edges[key]
            if comb < old_comb:
                print(f"[AUTO-MATCH] Duplicate transition {os.path.basename(s_img)} -> {os.path.basename(e_img)}: "
                      f"kept {os.path.basename(vp)} (MAE={comb:.1f}), skipped {os.path.basename(old_vp)} (MAE={old_comb:.1f})")
                raw_edges[key] = (comb, vp, s_mae, e_mae)
            else:
                print(f"[AUTO-MATCH] Duplicate transition {os.path.basename(s_img)} -> {os.path.basename(e_img)}: "
                      f"kept {os.path.basename(old_vp)} (MAE={old_comb:.1f}), skipped {os.path.basename(vp)} (MAE={comb:.1f})")

    if not raw_edges:
        return {}, {}

    # 2. Build directed relay graph from matched active nodes (automatically ignores stray ref photos!)
    out_adj = {}
    in_deg = {}
    out_deg = {}
    active_nodes = set()
    for (u, v), (comb, vp, sm, em) in raw_edges.items():
        active_nodes.add(u)
        active_nodes.add(v)
        out_adj.setdefault(u, []).append((v, vp, sm, em))
        in_deg[v] = in_deg.get(v, 0) + 1
        in_deg.setdefault(u, 0)
        out_deg[u] = out_deg.get(u, 0) + 1
        out_deg.setdefault(v, 0)

    def _cover_hint(p: str) -> int:
        bn = os.path.basename(p).lower()
        return 0 if any(tok in bn for tok in ("cover", "封面", "kf1", "kf01", "01_")) else 1

    # Root = unique node with in_deg == 0 and out_deg > 0 (cover slide KF1!)
    roots = [n for n in active_nodes if in_deg.get(n, 0) == 0 and out_deg.get(n, 0) > 0]
    if roots:
        roots.sort(key=lambda p: (_cover_hint(p), os.path.basename(p).lower()))
        start_node = roots[0]
    else:
        # Closed cycle fallback: prefer cover hint or lowest in_deg
        start_node = min(active_nodes, key=lambda p: (_cover_hint(p), in_deg.get(p, 0), os.path.basename(p).lower()))

    # 3. Traverse directed relay graph cleanly:
    #    Phase A: follow forward non-terminal nodes (out_deg > 0) -> KF1..KF5, T1..T4
    #    Phase B: loop-back edges to already-visited nodes -> T5 (KF5 -> KF3)
    #    Phase C: terminal/ending edges to out_deg == 0 nodes -> T6 (KF5 -> KF6), placing ending KF last!
    node_order = []
    visited = set()
    used_edges = set()
    ordered_edges = []  # (u, v, vp, sm, em)

    def register_node(n):
        if n not in visited:
            visited.add(n)
            node_order.append(n)

    def walk_forward(cur):
        register_node(cur)
        while True:
            cands = [e for e in out_adj.get(cur, []) if (cur, e[0]) not in used_edges]
            # Prefer forward unvisited non-terminal nodes first
            fwd_non_term = [e for e in cands if e[0] not in visited and out_deg.get(e[0], 0) > 0]
            if fwd_non_term:
                fwd_non_term.sort(key=lambda e: (-out_deg.get(e[0], 0), os.path.basename(e[0]).lower()))
                nxt, vp, sm, em = fwd_non_term[0]
                used_edges.add((cur, nxt))
                ordered_edges.append((cur, nxt, vp, sm, em))
                register_node(nxt)
                cur = nxt
                continue
            break

    walk_forward(start_node)

    # Walk any remaining unvisited non-terminal branches reachable from visited nodes
    changed = True
    while changed:
        changed = False
        for u in list(node_order):
            cands = [e for e in out_adj.get(u, []) if (u, e[0]) not in used_edges and e[0] not in visited and out_deg.get(e[0], 0) > 0]
            if cands:
                nxt, vp, sm, em = cands[0]
                used_edges.add((u, nxt))
                ordered_edges.append((u, nxt, vp, sm, em))
                walk_forward(nxt)
                changed = True
                break

    # Add loop-back edges (e.g., KF5 -> KF3) before terminal ending edges (KF5 -> KF6)!
    for u in list(node_order):
        loops = [e for e in out_adj.get(u, []) if (u, e[0]) not in used_edges and e[0] in visited]
        loops.sort(key=lambda e: node_order.index(e[0]))
        for nxt, vp, sm, em in loops:
            used_edges.add((u, nxt))
            ordered_edges.append((u, nxt, vp, sm, em))

    # Add terminal/ending edges (out_deg == 0, e.g., KF5 -> KF6) last!
    for u in list(node_order):
        terms = [e for e in out_adj.get(u, []) if (u, e[0]) not in used_edges and e[0] not in visited]
        terms.sort(key=lambda e: os.path.basename(e[0]).lower())
        for nxt, vp, sm, em in terms:
            used_edges.add((u, nxt))
            ordered_edges.append((u, nxt, vp, sm, em))
            register_node(nxt)

    # Disconnected leftover components fallback (if user dropped partial clips)
    for (u, v), (comb, vp, sm, em) in sorted(raw_edges.items(), key=lambda kv: os.path.basename(kv[1][1]).lower()):
        if (u, v) not in used_edges:
            register_node(u)
            register_node(v)
            used_edges.add((u, v))
            ordered_edges.append((u, v, vp, sm, em))

    kf_map = {f"KF{i}": path for i, path in enumerate(node_order, 1)}
    path_to_kf = {path: k for k, path in kf_map.items()}

    clip_jobs = {}
    print("[AUTO-MATCH] Visual first/last-frame & relay-graph matching activated:")
    for k, path in kf_map.items():
        print(f"  {k} <- {os.path.basename(path)} (in={in_deg.get(path,0)}, out={out_deg.get(path,0)})")
    for idx, (u, v, vp, sm, em) in enumerate(ordered_edges, 1):
        tag = f"T{idx}"
        k1, k2 = path_to_kf[u], path_to_kf[v]
        clip_jobs[tag] = (vp, u, v, k1, k2)
        print(f"  {tag}: {os.path.basename(vp)} -> {k1}({os.path.basename(u)}) -> {k2}({os.path.basename(v)}) [MAE=({sm:.1f},{em:.1f})]")

    return clip_jobs, kf_map


def resolve_ref(val: str, assets_dir: str, kfs: dict) -> str:
    if os.path.isabs(val) and os.path.exists(val):
        return val
    if val in kfs:
        return kfs[val]
    cand = os.path.join(assets_dir, val)
    if os.path.exists(cand):
        return os.path.abspath(cand)
    raise FileNotFoundError(f"Cannot resolve keyframe reference: {val}")


def img_small(path: str) -> np.ndarray:
    im = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        raise ValueError(f"Failed to read image: {path}")
    return cv2.resize(im, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)


def analyze_video_motion(vp: str, kf_start_path: str, kf_end_path: str):
    cap = cv2.VideoCapture(vp)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    frs = []
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        frs.append(cv2.resize(fr, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32))
    cap.release()
    n = len(frs)
    if n < 4:
        raise ValueError(f"Video has too few frames ({n}): {vp}")

    dur = n / fps
    ks = img_small(kf_start_path)
    ke = img_small(kf_end_path)
    diffs = [float(np.mean(np.abs(frs[i] - frs[i - 1]))) for i in range(1, n)]
    end_maes = [float(np.mean(np.abs(fr - ke))) for fr in frs]

    # 1. Trim dead static intro (up to 1.0s) so motion starts crisply on slide click
    t_start = 0.0
    for i, d in enumerate(diffs[: int(fps * 1.05)]):
        if d > 1.5:
            t_start = max(0.0, i / fps)
            break

    # 2. Trim dead static tail right after settling onto end_kf
    search_from = min(n - 1, max(int(n * 0.35), int(fps * 1.1)))
    min_end_mae = min(end_maes[search_from:])
    land_idx = n - 1
    for i in range(search_from, n):
        if end_maes[i] <= min_end_mae + 2.5 and (i >= n - 1 or diffs[i - 1] < 1.2):
            land_idx = i
            break
    t_end = min(dur, (land_idx / fps) + 0.18)
    if t_end - t_start < 1.75:
        t_end = min(dur, max(t_end, t_start + 2.15))

    s_idx = min(n - 1, max(0, int(round(t_start * fps))))
    e_idx = min(n - 1, max(0, int(round((t_end - 0.04) * fps))))
    mae_s = float(np.mean(np.abs(frs[s_idx] - ks)))
    mae_e = float(np.mean(np.abs(frs[e_idx] - ke)))
    return round(t_start, 3), round(t_end, 3), round(dur, 3), round(mae_s, 1), round(mae_e, 1)


def _warp_bidir(dis, f0, f1, alpha: float):
    g0 = cv2.cvtColor(f0, cv2.COLOR_BGR2GRAY)
    g1 = cv2.cvtColor(f1, cv2.COLOR_BGR2GRAY)
    h, w = g0.shape
    flow_f = dis.calc(g0, g1, None)
    flow_b = dis.calc(g1, g0, None)
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    w0 = cv2.remap(f0, gx - alpha * flow_f[:, :, 0], gy - alpha * flow_f[:, :, 1],
                   cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    w1 = cv2.remap(f1, gx - (1.0 - alpha) * flow_b[:, :, 0], gy - (1.0 - alpha) * flow_b[:, :, 1],
                   cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.addWeighted(w0, 1.0 - alpha, w1, alpha, 0.0)


def encode_smooth_anime(raw_p: str, t0: float, t1: float, out_p: str, fps_out: int, crf: int):
    """Deduplicate held 12fps-on-twos anime frames and interpolate cleanly with Bidirectional DIS Optical Flow."""
    cap = cv2.VideoCapture(raw_p)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    s_f = max(0, int(round(t0 * src_fps)))
    e_f = int(round(t1 * src_fps))
    if total > 0:
        e_f = min(total - 1, e_f)
        cap.set(cv2.CAP_PROP_POS_FRAMES, s_f)
        cur_idx = s_f
    else:
        cur_idx = 0

    uniq_frames = []
    uniq_times = []
    prev_small = None
    while cur_idx <= e_f:
        ok, fr = cap.read()
        if not ok:
            break
        idx = cur_idx
        cur_idx += 1
        if idx < s_f:
            continue
        if fr.shape[1] != 1920 or fr.shape[0] != 1080:
            fr = cv2.resize(fr, (1920, 1080), interpolation=cv2.INTER_LANCZOS4)
        sm = cv2.resize(fr, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)
        rel_t = (idx - s_f) / src_fps
        if prev_small is None or idx == e_f or float(np.mean(np.abs(sm - prev_small))) >= 0.45:
            uniq_frames.append(fr)
            uniq_times.append(rel_t)
            prev_small = sm
    cap.release()
    if not uniq_frames:
        raise RuntimeError(f"No frames decoded from {raw_p} in [{t0:.2f}s, {t1:.2f}s]")

    dur = max(0.2, uniq_times[-1] if uniq_times else (t1 - t0))
    n_out = max(2, int(round(dur * fps_out)))
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)

    ffmpeg_bin = resolve_ffmpeg()
    cmd = [
        ffmpeg_bin, "-y", "-loglevel", "error", "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", "1920x1080", "-pix_fmt", "bgr24", "-r", str(fps_out), "-i", "-",
        "-an", "-c:v", "libx264", "-profile:v", "main", "-level:v", "4.1",
        "-preset", "medium", "-crf", str(crf), "-maxrate", "8M", "-bufsize", "12M",
        "-bf", "0", "-g", str(max(12, int(round(fps_out)))), "-sc_threshold", "0",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        out_p,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    err_bytes = b""
    try:
        j = 0
        for i in range(n_out):
            t = (i / max(1, n_out - 1)) * dur
            while j + 1 < len(uniq_times) - 1 and uniq_times[j + 1] <= t:
                j += 1
            if j + 1 >= len(uniq_times) or uniq_times[j + 1] <= uniq_times[j]:
                out_fr = uniq_frames[j]
            else:
                alpha = max(0.0, min(1.0, (t - uniq_times[j]) / (uniq_times[j + 1] - uniq_times[j])))
                if alpha < 0.02:
                    out_fr = uniq_frames[j]
                elif alpha > 0.98:
                    out_fr = uniq_frames[j + 1]
                else:
                    out_fr = _warp_bidir(dis, uniq_frames[j], uniq_frames[j + 1], alpha)
            proc.stdin.write(out_fr.tobytes())
    finally:
        proc.stdin.close()
        err_bytes = proc.stderr.read() if proc.stderr else b""
        proc.wait()
    if proc.returncode != 0:
        err_msg = err_bytes.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg optical-flow encode failed for {out_p}: {err_msg}")


def probe_source_fps(path: str) -> float:
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    cap.release()
    return float(fps)


def encode_standard(raw_p: str, t0: float, t1: float, out_p: str, fps_out: int, crf: int):
    """Preserve native source FPS by default (fps_out == 0) to prevent 24->30fps 4:1 pulldown stutter!
    Uses H.264 Main Profile + zero B-frames (-bf 0) + 1s GOP for instant zero-lag PowerPoint/WPS hardware playback."""
    ffmpeg_bin = resolve_ffmpeg()
    src_fps = probe_source_fps(raw_p)
    eff_fps = fps_out if fps_out > 0 else max(12, int(round(src_fps)))
    vf_parts = ["scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos", "crop=1920:1080"]
    # Only apply fps filter if caller explicitly requested a DIFFERENT framerate than source!
    if fps_out > 0 and abs(fps_out - src_fps) > 0.5:
        vf_parts.append(f"fps={fps_out}")
    vf = ",".join(vf_parts)
    res = subprocess.run([
        ffmpeg_bin, "-y", "-loglevel", "error",
        "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}",
        "-i", raw_p,
        "-vf", vf,
        "-an", "-c:v", "libx264", "-profile:v", "main", "-level:v", "4.1",
        "-preset", "medium", "-crf", str(crf), "-maxrate", "8M", "-bufsize", "12M",
        "-bf", "0", "-g", str(eff_fps), "-sc_threshold", "0",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        out_p,
    ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if res.returncode != 0:
        err_msg = res.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg encode failed for {out_p}: {err_msg}")


def probe_duration(path: str) -> float:
    """Probe video duration cleanly: use ffprobe if installed, else parse ffmpeg -i stderr, else OpenCV."""
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin:
        try:
            out = subprocess.check_output(
                [ffprobe_bin, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", path],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            val = float(out)
            if val > 0:
                return val
        except Exception:
            pass

    try:
        ffmpeg_bin = resolve_ffmpeg()
        res = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-i", path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        txt = res.stderr.decode("utf-8", errors="replace")
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
        if m:
            dur = int(m.group(1)) * 3600.0 + int(m.group(2)) * 60.0 + float(m.group(3))
            if dur > 0:
                return dur
    except Exception:
        pass

    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total <= 0:
        total = 0
        while cap.read()[0]:
            total += 1
    cap.release()
    if total <= 0:
        raise RuntimeError(f"Unable to determine video duration for {path}")
    return total / float(fps)


ffprobe_duration = probe_duration


def main():
    ap = argparse.ArgumentParser(description="Trim & normalize AI transition videos for PPTX.")
    ap.add_argument("--assets-dir", required=True, help="Directory with keyframes and raw transition videos")
    ap.add_argument("--out-dir", required=True, help="Output directory for trimmed MP4s and clips_meta.json")
    ap.add_argument("--pairs-json", default=None, help="Optional JSON mapping clip tag -> [start_kf, end_kf] or {video, start_kf, end_kf}")
    ap.add_argument("--manual-trims-json", default=None, help="Optional JSON mapping clip tag -> [t_start, t_end]")
    ap.add_argument("--fps", type=int, default=0, help="Target FPS (0 = preserve native source FPS to prevent 24->30 pulldown stutter; 30/60 when using --smooth-anime)")
    ap.add_argument("--crf", type=int, default=18, help="H.264 CRF quality (lower is sharper)")
    ap.add_argument("--smooth-anime", action="store_true", help="Apply Bidirectional DIS optical-flow smoothing for 12fps-on-twos anime clips")
    ap.add_argument("--auto-match", action="store_true", help="Force visual first/last-frame auto-matching even if files have numeric prefixes")
    ap.add_argument("--qa-img", default=None, help="Optional output path for QA contact sheet JPG")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    kfs, vids, all_imgs, all_vids = discover_assets(args.assets_dir)

    manual_trims = {}
    if args.manual_trims_json and os.path.exists(args.manual_trims_json):
        with open(args.manual_trims_json, "r", encoding="utf-8") as f:
            manual_trims = json.load(f)

    clip_jobs = {}  # tag -> (vp, k1_path, k2_path, k1_key, k2_key)
    kf_map = {k: v for k, v in kfs.items() if re.match(r"^KF\d+$", k)}

    if args.pairs_json and os.path.exists(args.pairs_json):
        with open(args.pairs_json, "r", encoding="utf-8") as f:
            raw_pairs = json.load(f)
        for tag, spec in raw_pairs.items():
            if isinstance(spec, list) and len(spec) == 2:
                vp = vids.get(tag) or os.path.join(args.assets_dir, f"{tag}.mp4")
                k1_ref, k2_ref = spec[0], spec[1]
            elif isinstance(spec, dict):
                vref = spec.get("video", f"{tag}.mp4")
                vp = vref if os.path.isabs(vref) else os.path.join(args.assets_dir, vref)
                k1_ref, k2_ref = spec["start_kf"], spec["end_kf"]
            else:
                raise ValueError(f"Unsupported pairs entry for {tag}: {spec}")
            k1_p, k2_p = resolve_ref(k1_ref, args.assets_dir, kfs), resolve_ref(k2_ref, args.assets_dir, kfs)
            k1_k = k1_ref if re.match(r"^KF\d+$", str(k1_ref)) else os.path.basename(k1_p)
            k2_k = k2_ref if re.match(r"^KF\d+$", str(k2_ref)) else os.path.basename(k2_p)
            clip_jobs[tag] = (vp, k1_p, k2_p, k1_k, k2_k)
            if re.match(r"^KF\d+$", k1_k):
                kf_map[k1_k] = k1_p
            if re.match(r"^KF\d+$", k2_k):
                kf_map[k2_k] = k2_p
    else:
        use_visual = bool(args.auto_match)
        if not use_visual:
            inferred = build_default_pairs(kfs, vids)
            # Trigger automatic visual matching if any video wasn't matched OR if named pairs fail visual seam verification!
            if not inferred or len(inferred) < len(all_vids):
                use_visual = True
            else:
                for tag, (vp, k1_p, k2_p, _, _) in inferred.items():
                    ms, me = _quick_pair_mae(vp, k1_p, k2_p)
                    if ms > 22.0 or me > 22.0:
                        print(f"[AUTO-MATCH] Named pair {tag} ({os.path.basename(vp)}) failed visual seam check "
                              f"MAE=({ms:.1f},{me:.1f}) -> switching to visual auto-matching!")
                        use_visual = True
                        break
                if not use_visual:
                    clip_jobs = inferred

        if use_visual:
            clip_jobs, kf_map = visual_auto_match(all_imgs, all_vids)

    if not clip_jobs:
        print("ERROR: No transition video pairs found. Check --assets-dir or supply --pairs-json.", file=sys.stderr)
        sys.exit(1)

    print(f"[FFMPEG] Using: {resolve_ffmpeg()}")

    meta = {}
    qa_rows = []
    warnings = []

    for tag in sorted(clip_jobs.keys(), key=lambda s: int(re.sub(r"\D", "", s) or "0")):
        raw_p, k1_p, k2_p, k1_key, k2_key = clip_jobs[tag]
        if not os.path.exists(raw_p):
            raise FileNotFoundError(f"Missing video for {tag}: {raw_p}")

        t0, t1, raw_d, ms, me = analyze_video_motion(raw_p, k1_p, k2_p)
        if tag in manual_trims:
            t0, t1 = float(manual_trims[tag][0]), float(manual_trims[tag][1])

        out_p = os.path.abspath(os.path.join(args.out_dir, f"{tag}.mp4"))
        if args.smooth_anime:
            encode_smooth_anime(raw_p, t0, t1, out_p, args.fps if args.fps > 0 else 30, args.crf)
        else:
            encode_standard(raw_p, t0, t1, out_p, args.fps, args.crf)

        real_d = ffprobe_duration(out_p)
        delay_ms = int(round(real_d * 850))
        warn_flag = me > 28.0 or ms > 28.0
        if warn_flag:
            warnings.append(f"{tag}: high seam MAE (start={ms}, end={me}) — check for redraw/cut mismatch!")

        meta[tag] = {
            "clip": tag,
            "path": out_p,
            "source_video": os.path.basename(raw_p),
            "start_kf": k1_p,
            "end_kf": k2_p,
            "start_kf_key": k1_key,
            "end_kf_key": k2_key,
            "trim_start": t0,
            "trim_end": t1,
            "duration_s": round(real_d, 3),
            "text_delay_ms": delay_ms,
            "mae_start": ms,
            "mae_end": me,
            "seam_warning": warn_flag,
        }
        print(f"[{tag}] {os.path.basename(raw_p)} ({k1_key}->{k2_key}) raw={raw_d:.2f}s -> [{t0:.2f}..{t1:.2f}] = {real_d:.2f}s | delay={delay_ms}ms | MAE=({ms},{me})")

        cap = cv2.VideoCapture(out_p)
        frs = []
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            frs.append(fr)
        cap.release()
        if frs:
            n = len(frs)
            tiles = []
            for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
                im = cv2.resize(frs[min(n - 1, int(round(frac * (n - 1))))], (420, 236))
                cv2.rectangle(im, (4, 4), (170, 32), (0, 0, 0), -1)
                color = (0, 120, 255) if warn_flag else (0, 255, 255)
                cv2.putText(im, f"{tag} {real_d * frac:.2f}s", (10, 25),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.65, color, 2)
                tiles.append(im)
            qa_rows.append(np.hstack(tiles))

    meta_path = os.path.join(args.out_dir, "clips_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    kf_map_path = os.path.join(args.out_dir, "keyframes_map.json")
    ordered_kf_map = {
        k: kf_map[k] for k in sorted(kf_map.keys(), key=lambda s: int(re.sub(r"\D", "", s) or "0"))
    }
    with open(kf_map_path, "w", encoding="utf-8") as f:
        json.dump(ordered_kf_map, f, ensure_ascii=False, indent=2)

    qa_path = args.qa_img or os.path.join(args.out_dir, "qa_videos_grid.jpg")
    if qa_rows:
        grid = np.vstack(qa_rows)
        ok, buf = cv2.imencode(".jpg", grid, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        if ok:
            buf.tofile(qa_path)

    print(f"SAVED clips_meta:    {meta_path}")
    print(f"SAVED keyframes_map: {kf_map_path}")
    print(f"SAVED qa_grid:       {qa_path}")
    for w in warnings:
        print(f"WARNING: {w}")


if __name__ == "__main__":
    main()
