#!/usr/bin/env python3
"""Automatic blank-card safe-box detector for AI PPT keyframes.

Finds the largest clean interior axis-aligned rectangle inside each keyframe's
blank light card (or clean dark HUD panel for dark themes), converts it to
PowerPoint widescreen inches (13.333 x 7.5), and saves safe_boxes.json plus
a visual verification grid qa_safe_boxes.jpg.
"""

import argparse
import json
import os
import re
from pathlib import Path

import cv2
import numpy as np

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
SLIDE_W = 13.333
SLIDE_H = 7.500


def largest_interior_rect(mask: np.ndarray):
    """Exact O(H*W) largest axis-aligned rectangle of 1s inside a binary mask."""
    h, w = mask.shape
    heights = np.zeros(w, dtype=np.int32)
    best_area = 0
    best_rect = (0, 0, 0, 0)  # x0, y0, x1, y1 (exclusive x1, y1)

    for y in range(h):
        row = mask[y]
        heights = np.where(row > 0, heights + 1, 0)
        stack = []
        for x in range(w + 1):
            cur_h = int(heights[x]) if x < w else 0
            start_x = x
            while stack and stack[-1][1] > cur_h:
                sx, sh = stack.pop()
                area = sh * (x - sx)
                if area > best_area:
                    best_area = area
                    best_rect = (sx, y - sh + 1, x, y + 1)
                start_x = sx
            if not stack or stack[-1][1] < cur_h:
                stack.append((start_x, cur_h))
    return best_area, best_rect


def detect_card_box(img_bgr: np.ndarray, is_cover: bool = False):
    """Return safe_box [left, top, width, height] in inches + diagnostics."""
    w_s, h_s = 320, 180
    small = cv2.resize(img_bgr, (w_s, h_s), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    grad = cv2.GaussianBlur(np.sqrt(gx * gx + gy * gy), (5, 5), 0)

    L = lab[:, :, 0]
    S = hsv[:, :, 1]

    # Exclude outer 2% border to avoid frame artifacts
    border_ok = np.zeros((h_s, w_s), dtype=np.uint8)
    border_ok[4 : h_s - 4, 6 : w_s - 6] = 1

    def clean_and_find(raw_mask: np.ndarray):
        m = (raw_mask & (border_ok > 0)).astype(np.uint8)
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        m = cv2.erode(m, np.ones((3, 3), np.uint8), iterations=1)
        return largest_interior_rect(m)

    # 1. Cover shortcut: check if bottom 28% band is cleaner than a light card
    light_mask = (L > 192) & (S < 68) & (grad < 22.0)
    area_light, rect_light = clean_and_find(light_mask)
    ratio_light = area_light / float(w_s * h_s)

    if is_cover and ratio_light < 0.24:
        return {
            "safe_box": [1.80, 5.15, 9.73, 2.05],
            "area_ratio": 0.20,
            "card_tone": "dark",
            "mode": "cover_bottom_band",
        }

    # 2. Primary: blank light/cream/ice-white card
    if ratio_light >= 0.14:
        x0, y0, x1, y1 = rect_light
        tone, mode = "light", "light_card"
    else:
        # 3. Fallback: clean dark HUD/slate panel (e.g., cyber_neon theme)
        dark_mask = (L < 82) & (grad < 16.0)
        area_dark, rect_dark = clean_and_find(dark_mask)
        ratio_dark = area_dark / float(w_s * h_s)
        if ratio_dark >= 0.16:
            x0, y0, x1, y1 = rect_dark
            tone, mode = "dark", "dark_panel"
        else:
            # 4. Safe fallback centered panel
            return {
                "safe_box": [1.10, 0.95, 7.20, 5.65],
                "area_ratio": 0.41,
                "card_tone": "light",
                "mode": "fallback_default",
            }

    # Convert to slide inches and apply neat breathing inset margin
    left = (x0 / w_s) * SLIDE_W
    top = (y0 / h_s) * SLIDE_H
    width = ((x1 - x0) / w_s) * SLIDE_W
    height = ((y1 - y0) / h_s) * SLIDE_H

    pad_x = max(0.11, min(0.24, width * 0.028))
    pad_y = max(0.09, min(0.20, height * 0.025))
    left = round(left + pad_x, 2)
    top = round(top + pad_y, 2)
    width = round(max(2.5, width - 2 * pad_x), 2)
    height = round(max(2.0, height - 2 * pad_y), 2)

    return {
        "safe_box": [left, top, width, height],
        "area_ratio": round((width * height) / (SLIDE_W * SLIDE_H), 3),
        "card_tone": tone,
        "mode": mode,
    }


def _load_kf_mapping(assets_dir: str, out_json: str, clips_meta_arg: str = None, kf_map_arg: str = None):
    """Load exact KF1..KFn -> image path mapping produced by prepare_videos.py (supports unnumbered/random filenames).
    Auto-discovers sibling videos_trimmed/keyframes_map.json or clips_meta.json next to --out-json even if omitted!"""
    assets_abs = os.path.normcase(os.path.abspath(assets_dir))

    def _from_kf_map(path: str):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        out = {}
        for k, v in data.items():
            if re.match(r"^KF\d+$", str(k)) and isinstance(v, str) and os.path.isfile(v):
                out[k] = os.path.abspath(v)
        return out

    def _from_clips_meta(path: str):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        out = {}
        for info in data.values():
            if not isinstance(info, dict):
                continue
            for kk, pk in (("start_kf_key", "start_kf"), ("end_kf_key", "end_kf")):
                k = info.get(kk)
                p = info.get(pk)
                if k and re.match(r"^KF\d+$", str(k)) and p and os.path.isfile(p):
                    out[k] = os.path.abspath(p)
        return out

    def _belongs_to_assets(mapping: dict) -> bool:
        if not mapping:
            return False
        return any(os.path.normcase(os.path.dirname(p)) == assets_abs for p in mapping.values())

    # 1. Explicit args first
    if kf_map_arg and os.path.isfile(kf_map_arg):
        m = _from_kf_map(kf_map_arg)
        if m:
            return m, kf_map_arg
    if clips_meta_arg and os.path.isfile(clips_meta_arg):
        sib_km = os.path.join(os.path.dirname(os.path.abspath(clips_meta_arg)), "keyframes_map.json")
        if os.path.isfile(sib_km):
            m = _from_kf_map(sib_km)
            if m:
                return m, sib_km
        m = _from_clips_meta(clips_meta_arg)
        if m:
            return m, clips_meta_arg

    # 2. Automatic sibling discovery relative to --out-json (only accepted if paths belong to --assets-dir!)
    out_dir = os.path.dirname(os.path.abspath(out_json))
    for cand_type, cand_path in (
        ("km", os.path.join(out_dir, "videos_trimmed", "keyframes_map.json")),
        ("cm", os.path.join(out_dir, "videos_trimmed", "clips_meta.json")),
        ("km", os.path.join(out_dir, "keyframes_map.json")),
        ("cm", os.path.join(out_dir, "clips_meta.json")),
    ):
        if os.path.isfile(cand_path):
            try:
                m = _from_kf_map(cand_path) if cand_type == "km" else _from_clips_meta(cand_path)
                if _belongs_to_assets(m):
                    return m, cand_path
            except Exception:
                continue
    return {}, None


def main():
    ap = argparse.ArgumentParser(description="Detect blank content card safe boxes on PPT keyframes.")
    ap.add_argument("--assets-dir", required=True, help="Directory containing keyframe PNG/JPG files")
    ap.add_argument("--out-json", required=True, help="Output JSON path for safe_boxes.json")
    ap.add_argument("--clips-meta", default=None, help="Optional clips_meta.json from prepare_videos.py for auto-matched KF1..KFn order")
    ap.add_argument("--keyframes-map", default=None, help="Optional keyframes_map.json from prepare_videos.py")
    ap.add_argument("--qa-img", default=None, help="Output QA visual overlay JPG path")
    args = ap.parse_args()

    kf_mapping, map_src = _load_kf_mapping(args.assets_dir, args.out_json, args.clips_meta, args.keyframes_map)
    ordered_items = []  # list of (kf_key, Path)

    if kf_mapping:
        print(f"[SAFE-BOX] Loaded visually matched KF mapping from {map_src} ({len(kf_mapping)} keyframes)")
        for k in sorted(kf_mapping.keys(), key=lambda s: int(re.sub(r"\D", "", s) or "0")):
            ordered_items.append((k, Path(kf_mapping[k])))
    else:
        p = Path(args.assets_dir)
        img_files = sorted([
            f for f in p.iterdir()
            if f.is_file()
            and f.suffix.lower() in IMAGE_EXTS
            and not f.name.lower().startswith(("qa_", "preview_", ".", "_"))
        ])
        if not img_files:
            raise FileNotFoundError(f"No keyframe images found in {args.assets_dir}")
        for idx, f in enumerate(img_files, 1):
            m = re.match(r"^(?:KF|kf|图)0*(\d{1,2})(?:[^0-9]|$)", f.stem) or re.match(r"^0*(\d{1,2})(?:[_ -]|$)", f.stem)
            kf_key = f"KF{int(m.group(1))}" if (m and 1 <= int(m.group(1)) <= 30) else f"KF{idx}"
            ordered_items.append((kf_key, f))

    results = {}
    tiles = []

    for kf_key, f in ordered_items:
        im = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_COLOR)
        if im is None:
            continue
        is_cover = (kf_key == "KF1") or ("cover" in f.stem.lower()) or ("封面" in f.stem)

        info = detect_card_box(im, is_cover=is_cover)
        info["path"] = str(f.resolve())
        info["filename"] = f.name

        results[kf_key] = info
        results[f.name] = info
        print(f"[{kf_key}] {f.name:28s} -> safe_box={info['safe_box']} | tone={info['card_tone']} | mode={info['mode']}")

        # Draw visual verification tile
        vis = cv2.resize(im, (640, 360), interpolation=cv2.INTER_AREA)
        l, t, w, h = info["safe_box"]
        px0, py0 = int(round((l / SLIDE_W) * 640)), int(round((t / SLIDE_H) * 360))
        px1, py1 = int(round(((l + w) / SLIDE_W) * 640)), int(round(((t + h) / SLIDE_H) * 360))
        cv2.rectangle(vis, (px0, py0), (px1, py1), (0, 210, 80), 3)
        cv2.rectangle(vis, (6, 6), (390, 38), (20, 20, 25), -1)
        cv2.putText(vis, f"{kf_key} [{l:.2f},{t:.2f},{w:.2f}x{h:.2f}] ({info['mode']})",
                    (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (100, 255, 160), 2)
        tiles.append(vis)

    os.makedirs(os.path.dirname(os.path.abspath(args.out_json)), exist_ok=True)
    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)

    qa_path = args.qa_img or os.path.join(os.path.dirname(os.path.abspath(args.out_json)), "qa_safe_boxes.jpg")
    if tiles:
        cols = 2 if len(tiles) >= 2 else 1
        rows = []
        for i in range(0, len(tiles), cols):
            row_t = tiles[i : i + cols]
            while len(row_t) < cols:
                row_t.append(np.zeros_like(tiles[0]))
            rows.append(np.hstack(row_t))
        grid = np.vstack(rows)
        ok, buf = cv2.imencode(".jpg", grid, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if ok:
            buf.tofile(qa_path)
        print(f"SAVED qa_safe_boxes: {qa_path}")

    print(f"SAVED safe_boxes:    {args.out_json}")


if __name__ == "__main__":
    main()
