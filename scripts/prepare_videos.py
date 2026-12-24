#!/usr/bin/env python3
"""Universal video trimmer & normalizer for AI Motion PPT transitions.

Trims dead frozen intro/tail frames without speeding up motion, optional
bidirectional DIS optical-flow smoothing for 12fps-on-twos anime renders,
re-encodes clean 1080p muted H.264 with single-GOP landing crispness, and
writes clips_meta.json + qa_videos_grid.jpg.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm"}


def discover_assets(assets_dir: str):
    """Discover keyframes (KF1..KFn or 01_..0n_) and transition videos (T1..Tm)."""
    p = Path(assets_dir)
    kfs = {}
    vids = {}
    for f in sorted(p.iterdir()):
        if not f.is_file():
            continue
        ext = f.suffix.lower()
        stem = f.stem
        if ext in IMAGE_EXTS:
            m = re.match(r"^(?:KF|kf|图)?0*(\d+)", stem)
            if m:
                kfs[f"KF{int(m.group(1))}"] = str(f.resolve())
            kfs[f.name] = str(f.resolve())
            kfs[stem] = str(f.resolve())
        elif ext in VIDEO_EXTS:
            m = re.match(r"^(?:T|t|V|v|视频)?0*(\d+)", stem)
            if m:
                vids[f"T{int(m.group(1))}"] = str(f.resolve())
    return kfs, vids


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
                pairs[tk] = (kfs[k1], kfs[k2])
        return pairs

    # Linear relay fallback: T_i connects KF_i -> KF_{i+1}
    for tk in t_keys:
        idx = int(re.sub(r"\D", "", tk))
        k1, k2 = f"KF{idx}", f"KF{idx + 1}"
        if k1 in kfs and k2 in kfs:
            pairs[tk] = (kfs[k1], kfs[k2])
    return pairs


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
    e_f = min(total - 1, int(round(t1 * src_fps)))
    cap.set(cv2.CAP_PROP_POS_FRAMES, s_f)

    uniq_frames = []
    uniq_times = []
    prev_small = None
    for idx in range(s_f, e_f + 1):
        ok, fr = cap.read()
        if not ok:
            break
        if fr.shape[1] != 1920 or fr.shape[0] != 1080:
            fr = cv2.resize(fr, (1920, 1080), interpolation=cv2.INTER_LANCZOS4)
        sm = cv2.resize(fr, (160, 90), interpolation=cv2.INTER_AREA).astype(np.float32)
        rel_t = (idx - s_f) / src_fps
        if prev_small is None or idx == e_f or float(np.mean(np.abs(sm - prev_small))) >= 0.45:
            uniq_frames.append(fr)
            uniq_times.append(rel_t)
            prev_small = sm
    cap.release()

    dur = max(0.2, uniq_times[-1] if uniq_times else (t1 - t0))
    n_out = max(2, int(round(dur * fps_out)))
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)

    cmd = [
        "ffmpeg", "-y", "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", "1920x1080", "-pix_fmt", "bgr24", "-r", str(fps_out), "-i", "-",
        "-an", "-c:v", "libx264", "-profile:v", "main", "-level:v", "4.1",
        "-preset", "medium", "-crf", str(crf), "-maxrate", "8M", "-bufsize", "12M",
        "-bf", "0", "-g", str(max(12, int(round(fps_out)))), "-sc_threshold", "0",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        out_p,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg optical-flow encode failed for {out_p}")


def probe_source_fps(path: str) -> float:
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    cap.release()
    return float(fps)


def encode_standard(raw_p: str, t0: float, t1: float, out_p: str, fps_out: int, crf: int):
    """Preserve native source FPS by default (fps_out == 0) to prevent 24->30fps 4:1 pulldown stutter!
    Uses H.264 Main Profile + zero B-frames (-bf 0) + 1s GOP for instant zero-lag PowerPoint/WPS hardware playback."""
    src_fps = probe_source_fps(raw_p)
    eff_fps = fps_out if fps_out > 0 else max(12, int(round(src_fps)))
    vf_parts = ["scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos", "crop=1920:1080"]
    # Only apply fps filter if caller explicitly requested a DIFFERENT framerate than source!
    if fps_out > 0 and abs(fps_out - src_fps) > 0.5:
        vf_parts.append(f"fps={fps_out}")
    vf = ",".join(vf_parts)
    subprocess.run([
        "ffmpeg", "-y",
        "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}",
        "-i", raw_p,
        "-vf", vf,
        "-an", "-c:v", "libx264", "-profile:v", "main", "-level:v", "4.1",
        "-preset", "medium", "-crf", str(crf), "-maxrate", "8M", "-bufsize", "12M",
        "-bf", "0", "-g", str(eff_fps), "-sc_threshold", "0",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        out_p,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ffprobe_duration(path: str) -> float:
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", path],
        text=True,
    ).strip()
    return float(out)


def main():
    ap = argparse.ArgumentParser(description="Trim & normalize AI transition videos for PPTX.")
    ap.add_argument("--assets-dir", required=True, help="Directory with keyframes and raw transition videos")
    ap.add_argument("--out-dir", required=True, help="Output directory for trimmed MP4s and clips_meta.json")
    ap.add_argument("--pairs-json", default=None, help="Optional JSON mapping clip tag -> [start_kf, end_kf] or {video, start_kf, end_kf}")
    ap.add_argument("--manual-trims-json", default=None, help="Optional JSON mapping clip tag -> [t_start, t_end]")
    ap.add_argument("--fps", type=int, default=0, help="Target FPS (0 = preserve native source FPS to prevent 24->30 pulldown stutter; 30/60 when using --smooth-anime)")
    ap.add_argument("--crf", type=int, default=18, help="H.264 CRF quality (lower is sharper)")
    ap.add_argument("--smooth-anime", action="store_true", help="Apply Bidirectional DIS optical-flow smoothing for 12fps-on-twos anime clips")
    ap.add_argument("--qa-img", default=None, help="Optional output path for QA contact sheet JPG")
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    kfs, vids = discover_assets(args.assets_dir)

    manual_trims = {}
    if args.manual_trims_json and os.path.exists(args.manual_trims_json):
        with open(args.manual_trims_json, "r", encoding="utf-8") as f:
            manual_trims = json.load(f)

    clip_jobs = {}
    if args.pairs_json and os.path.exists(args.pairs_json):
        with open(args.pairs_json, "r", encoding="utf-8") as f:
            raw_pairs = json.load(f)
        for tag, spec in raw_pairs.items():
            if isinstance(spec, list) and len(spec) == 2:
                vp = vids.get(tag) or os.path.join(args.assets_dir, f"{tag}.mp4")
                k1, k2 = resolve_ref(spec[0], args.assets_dir, kfs), resolve_ref(spec[1], args.assets_dir, kfs)
            elif isinstance(spec, dict):
                vref = spec.get("video", f"{tag}.mp4")
                vp = vref if os.path.isabs(vref) else os.path.join(args.assets_dir, vref)
                k1 = resolve_ref(spec["start_kf"], args.assets_dir, kfs)
                k2 = resolve_ref(spec["end_kf"], args.assets_dir, kfs)
            else:
                raise ValueError(f"Unsupported pairs entry for {tag}: {spec}")
            clip_jobs[tag] = (vp, k1, k2)
    else:
        inferred = build_default_pairs(kfs, vids)
        for tag, (k1, k2) in inferred.items():
            clip_jobs[tag] = (vids[tag], k1, k2)

    if not clip_jobs:
        print("ERROR: No transition video pairs found. Check --assets-dir or supply --pairs-json.", file=sys.stderr)
        sys.exit(1)

    meta = {}
    qa_rows = []
    warnings = []

    for tag in sorted(clip_jobs.keys(), key=lambda s: int(re.sub(r"\D", "", s) or "0")):
        raw_p, k1_p, k2_p = clip_jobs[tag]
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
            "start_kf": k1_p,
            "end_kf": k2_p,
            "trim_start": t0,
            "trim_end": t1,
            "duration_s": round(real_d, 3),
            "text_delay_ms": delay_ms,
            "mae_start": ms,
            "mae_end": me,
            "seam_warning": warn_flag,
        }
        print(f"[{tag}] raw={raw_d:.2f}s -> [{t0:.2f}..{t1:.2f}] = {real_d:.2f}s | delay={delay_ms}ms | MAE=({ms},{me})")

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

    qa_path = args.qa_img or os.path.join(args.out_dir, "qa_videos_grid.jpg")
    if qa_rows:
        grid = np.vstack(qa_rows)
        ok, buf = cv2.imencode(".jpg", grid, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
        if ok:
            buf.tofile(qa_path)

    print(f"SAVED clips_meta: {meta_path}")
    print(f"SAVED qa_grid:    {qa_path}")
    for w in warnings:
        print(f"WARNING: {w}")


if __name__ == "__main__":
    main()
