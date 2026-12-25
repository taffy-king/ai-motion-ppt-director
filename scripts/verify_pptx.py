#!/usr/bin/env python3
"""Automated structural, animation-timing, and visual QA verifier for AI Motion PPTX."""

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from lxml import etree

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = {"p": P_NS, "a": A_NS, "r": R_NS}


def audit_pptx_structure(pptx_path: str):
    errors = []
    warnings = []
    motion_slides = 0
    chart_count = 0
    table_count = 0

    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = zf.namelist()
        slide_files = sorted(
            [n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml")],
            key=lambda s: int("".join(ch for ch in os.path.basename(s) if ch.isdigit())),
        )
        if not slide_files:
            return ["PPTX contains 0 slides!"], [], {}

        for idx, sfile in enumerate(slide_files, 1):
            root = etree.fromstring(zf.read(sfile))
            rels_path = f"ppt/slides/_rels/{os.path.basename(sfile)}.rels"
            rels_xml = etree.fromstring(zf.read(rels_path)) if rels_path in names else None

            # Check slide transition conflict
            if root.find(f"{{{P_NS}}}transition") is not None:
                errors.append(f"Slide {idx}: has <p:transition> — must be None to avoid black flash!")

            # Count charts & tables
            chart_count += len(root.xpath(".//c:chart", namespaces={"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}))
            table_count += len(root.xpath(".//a:tbl", namespaces=NS))

            # Check whether this slide has embedded video
            has_video_rel = False
            if rels_xml is not None:
                for rel in rels_xml:
                    if "video" in rel.attrib.get("Type", "") or rel.attrib.get("Target", "").endswith(".mp4"):
                        has_video_rel = True
                        break

            if has_video_rel:
                motion_slides += 1
                # 1. Poster frame check
                vid_pics = root.xpath(".//p:pic[.//a:videoFile]", namespaces=NS)
                if not vid_pics:
                    errors.append(f"Slide {idx}: video rel present but no <p:pic>/<a:videoFile> found")
                else:
                    if not vid_pics[0].xpath(".//p:blipFill/a:blip/@r:embed", namespaces=NS):
                        errors.append(f"Slide {idx}: video missing poster frame image (will flash black!)")
                    if vid_pics[0].xpath('.//a:hlinkClick[@action="ppaction://media"]', namespaces=NS):
                        errors.append(f"Slide {idx}: video still has click-to-pause ppaction://media link")

                # 2. 99% solid-fill anti-misclick shield check
                shields = root.xpath('.//p:sp[.//p:cNvPr[@name="防误触盾牌"]]', namespaces=NS)
                if not shields:
                    errors.append(f"Slide {idx}: missing 99% solid-fill anti-misclick shield ('防误触盾牌')")
                else:
                    alpha = shields[0].xpath(".//p:spPr/a:solidFill/a:srgbClr/a:alpha/@val", namespaces=NS)
                    if not alpha or alpha[0] != "1":
                        errors.append(f"Slide {idx}: shield missing solidFill alpha=1 (got {alpha})")

                # 3. Native OOXML timing check
                timing = root.find(f"{{{P_NS}}}timing")
                if timing is None:
                    errors.append(f"Slide {idx}: missing <p:timing> auto-play/fade block")
                else:
                    plays = timing.xpath('.//p:cmd[@cmd="playFrom(0.0)"]', namespaces=NS)
                    if not plays:
                        errors.append(f"Slide {idx}: timing missing playFrom(0.0) auto-play")
                    mutes = timing.xpath('.//p:cMediaNode[@mute="1"]', namespaces=NS)
                    if not mutes:
                        warnings.append(f"Slide {idx}: video not muted in <p:cMediaNode>")
                    click_traps = timing.xpath('.//p:cTn[@nodeType="clickEffect"]', namespaces=NS)
                    if click_traps:
                        errors.append(f"Slide {idx}: found {len(click_traps)} accidental clickEffect triggers!")
                    with_fx = timing.xpath('.//p:cTn[@nodeType="withEffect"]', namespaces=NS)
                    if len(with_fx) < 2:
                        warnings.append(f"Slide {idx}: very few withEffect animations ({len(with_fx)})")

    summary = {
        "total_slides": len(slide_files),
        "motion_slides": motion_slides,
        "native_charts": chart_count,
        "native_tables": table_count,
    }
    return errors, warnings, summary


def try_render_qa_grid(static_pptx: str, qa_dir: str):
    """Render static QA deck to PNGs using PowerPoint COM (Windows) or LibreOffice (Linux/macOS)."""
    os.makedirs(qa_dir, exist_ok=True)
    pngs = []

    # Clean stale rendered slide PNGs from prior runs
    for old_png in Path(qa_dir).glob("*.png"):
        if old_png.stem.lower().startswith(("slide", "幻灯片")):
            try:
                old_png.unlink()
            except OSError:
                pass

    # Method 1: Windows Microsoft PowerPoint COM
    if sys.platform == "win32":
        try:
            import win32com.client
            app = win32com.client.Dispatch("PowerPoint.Application")
            had_open = app.Presentations.Count > 0
            pres = app.Presentations.Open(os.path.abspath(static_pptx), WithWindow=False)
            pres.Export(os.path.abspath(qa_dir), "PNG", 960, 540)
            pres.Close()
            if not had_open and app.Presentations.Count == 0:
                app.Quit()
            pngs = sorted(
                Path(qa_dir).glob("*.PNG"),
                key=lambda p: int("".join(c for c in p.stem if c.isdigit()) or "0"),
            )
            if not pngs:
                pngs = sorted(
                    Path(qa_dir).glob("*.png"),
                    key=lambda p: int("".join(c for c in p.stem if c.isdigit()) or "0"),
                )
        except Exception as exc:
            print(f"[INFO] PowerPoint COM export unavailable ({exc}); trying LibreOffice...")

    # Method 2: LibreOffice headless -> PDF -> pdftoppm
    if not pngs and shutil.which("soffice"):
        try:
            subprocess.run(
                ["soffice", "--headless", "--convert-to", "pdf", "--outdir", qa_dir, static_pptx],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            pdf_path = os.path.join(qa_dir, Path(static_pptx).stem + ".pdf")
            if os.path.exists(pdf_path) and shutil.which("pdftoppm"):
                subprocess.run(
                    ["pdftoppm", "-png", "-r", "120", pdf_path, os.path.join(qa_dir, "slide")],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                pngs = sorted(Path(qa_dir).glob("slide-*.png"))
        except Exception as exc:
            print(f"[INFO] LibreOffice render skipped ({exc})")

    if not pngs:
        return None

    try:
        import cv2
        import numpy as np
        tiles = []
        for idx, p in enumerate(pngs, 1):
            im = cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_COLOR)
            if im is None:
                continue
            im = cv2.resize(im, (480, 270), interpolation=cv2.INTER_AREA)
            cv2.rectangle(im, (4, 4), (72, 32), (20, 20, 25), -1)
            cv2.putText(im, f"P{idx:02d}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (0, 255, 220), 2)
            tiles.append(im)
        cols = 3 if len(tiles) >= 6 else min(2, len(tiles))
        rows = []
        for i in range(0, len(tiles), cols):
            r = tiles[i : i + cols]
            while len(r) < cols:
                r.append(np.full_like(tiles[0], 24))
            rows.append(np.hstack(r))
        grid = np.vstack(rows)
        out_jpg = os.path.join(qa_dir, "qa_slides_grid.jpg")
        ok, buf = cv2.imencode(".jpg", grid, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if ok:
            buf.tofile(out_jpg)
            return out_jpg
    except Exception as exc:
        print(f"[INFO] Failed to stitch QA grid ({exc})")
    return None


def main():
    ap = argparse.ArgumentParser(description="Verify structural integrity & render QA grid of AI Motion PPTX.")
    ap.add_argument("--pptx", required=True, help="Final motion .pptx file to verify")
    ap.add_argument("--static-qa", default=None, help="Optional static QA .pptx for PNG slide export")
    ap.add_argument("--qa-dir", default=None, help="Directory for rendered PNGs and qa_slides_grid.jpg")
    args = ap.parse_args()

    errors, warnings, summary = audit_pptx_structure(args.pptx)
    print(f"=== PPTX AUDIT: {os.path.basename(args.pptx)} ===")
    print(f"Slides={summary.get('total_slides')} | MotionSlides={summary.get('motion_slides')} | "
          f"NativeCharts={summary.get('native_charts')} | NativeTables={summary.get('native_tables')}")
    for w in warnings:
        print(f"  [WARN] {w}")
    for e in errors:
        print(f"  [FAIL] {e}")

    if args.static_qa and args.qa_dir and os.path.exists(args.static_qa):
        grid = try_render_qa_grid(args.static_qa, args.qa_dir)
        if grid:
            print(f"SAVED QA SLIDES GRID: {grid}")

    if errors:
        print(f"RESULT: FAILED ({len(errors)} errors)")
        sys.exit(1)
    print("RESULT: PASSED (0 structural/timing defects)")


if __name__ == "__main__":
    main()
