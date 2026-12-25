#!/usr/bin/env python3
"""Universal Theme-Adaptive Motion PPTX Assembly Engine.

Builds 100% native editable PowerPoint/WPS decks (.pptx) from a declarative
deck_spec.json + clips_meta.json + safe_boxes.json with:
- 5 visual style presets (anime_clean, comic_pop, editorial_luxury, cyber_neon, guofeng_ink)
- 12 responsive native editable slide layouts (including real Excel charts & native tables)
- 4-layer sandwich: muted 16:9 transition video + start_kf poster frame ->
  99% solid-fill anti-misclick shield -> themed cards/decor -> staggered delayed fade-in
- Pure OOXML <p:timing> (auto playFrom(0.0), zero click traps, transition=None)
"""

import argparse
import json
import os
import re
import tempfile
from pathlib import Path

from lxml import etree
from PIL import Image as PILImage
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
SLIDE_W = 13.333
SLIDE_H = 7.500


def _p(tag: str) -> str:
    return f"{{{P_NS}}}{tag}"


def hex_rgb(val: str) -> RGBColor:
    s = val.strip().lstrip("#")
    return RGBColor(int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))


PRESET_DEFAULTS = {
    "anime_clean": {
        "font_cn": "微软雅黑",
        "font_en": "Segoe UI",
        "primary": "#2B6CB0",
        "secondary": "#1B2A4A",
        "accent": "#C94A5A",
        "dark_ink": "#1A2233",
        "muted_ink": "#56637A",
        "card_bg": "#FFFFFF",
        "card_border": "#CBD9EC",
        "badge_text": "#FFFFFF",
        "soft_tint": "#EDF4FC",
        "rounded": True,
        "tilt": 0.0,
        "hard_shadow": False,
        "border_pt": 1.25,
    },
    "comic_pop": {
        "font_cn": "微软雅黑",
        "font_en": "Arial Black",
        "primary": "#E31E26",
        "secondary": "#141418",
        "accent": "#FFD43B",
        "dark_ink": "#141418",
        "muted_ink": "#5A565E",
        "card_bg": "#FFFDF8",
        "card_border": "#141418",
        "badge_text": "#FFFFFF",
        "soft_tint": "#FDECEC",
        "rounded": False,
        "tilt": -1.2,
        "hard_shadow": True,
        "border_pt": 1.75,
    },
    "editorial_luxury": {
        "font_cn": "微软雅黑",
        "font_en": "Georgia",
        "primary": "#1F2937",
        "secondary": "#111827",
        "accent": "#C89B3C",
        "dark_ink": "#111827",
        "muted_ink": "#6B7280",
        "card_bg": "#FFFFFF",
        "card_border": "#D1D5DB",
        "badge_text": "#FFFFFF",
        "soft_tint": "#F7F6F2",
        "rounded": False,
        "tilt": 0.0,
        "hard_shadow": False,
        "border_pt": 1.0,
    },
    "cyber_neon": {
        "font_cn": "微软雅黑",
        "font_en": "Consolas",
        "primary": "#00D4FF",
        "secondary": "#0F172A",
        "accent": "#A855F7",
        "dark_ink": "#F1F5F9",
        "muted_ink": "#94A3B8",
        "card_bg": "#111C33",
        "card_border": "#00D4FF",
        "badge_text": "#0B1020",
        "soft_tint": "#1A2744",
        "rounded": True,
        "tilt": 0.0,
        "hard_shadow": False,
        "border_pt": 1.5,
    },
    "guofeng_ink": {
        "font_cn": "微软雅黑",
        "font_en": "Georgia",
        "primary": "#B83227",
        "secondary": "#23272E",
        "accent": "#C69C4E",
        "dark_ink": "#23272E",
        "muted_ink": "#665E52",
        "card_bg": "#FAF6EE",
        "card_border": "#C69C4E",
        "badge_text": "#FAF6EE",
        "soft_tint": "#F3EBDC",
        "rounded": False,
        "tilt": 0.0,
        "hard_shadow": False,
        "border_pt": 1.25,
    },
}


class Theme:
    def __init__(self, raw_theme: dict):
        preset = (raw_theme or {}).get("preset", "anime_clean")
        base = dict(PRESET_DEFAULTS.get(preset, PRESET_DEFAULTS["anime_clean"]))
        for k, v in (raw_theme or {}).items():
            if v is not None:
                base[k] = v
        self.preset = preset
        self.font_cn = base["font_cn"]
        self.font_en = base["font_en"]
        self.primary = hex_rgb(base["primary"])
        self.secondary = hex_rgb(base["secondary"])
        self.accent = hex_rgb(base["accent"])
        self.dark_ink = hex_rgb(base["dark_ink"])
        self.muted_ink = hex_rgb(base["muted_ink"])
        self.card_bg = hex_rgb(base["card_bg"])
        self.card_border = hex_rgb(base["card_border"])
        self.badge_text = hex_rgb(base["badge_text"])
        self.soft_tint = hex_rgb(base["soft_tint"])
        self.white = RGBColor(0xFF, 0xFF, 0xFF)
        self.black = RGBColor(0x14, 0x14, 0x18)
        self.rounded = bool(base["rounded"])
        self.tilt = float(base["tilt"])
        self.hard_shadow = bool(base["hard_shadow"])
        self.border_pt = float(base["border_pt"])
        card_luma = 0.299 * self.card_bg[0] + 0.587 * self.card_bg[1] + 0.114 * self.card_bg[2]
        self.is_dark = (preset == "cyber_neon") or (card_luma < 110)
        self.heading_ink = self.dark_ink if self.is_dark else self.secondary


def add_rect(slide, left, top, width, height, fill_color, border_color=None,
             border_pt=1.25, rounded=False, rotation=0.0):
    st = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    sh = slide.shapes.add_shape(st, Inches(left), Inches(top), Inches(width), Inches(height))
    if rounded and len(sh.adjustments) > 0:
        sh.adjustments[0] = 0.08
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill_color
    if border_color is not None:
        sh.line.color.rgb = border_color
        sh.line.width = Pt(border_pt)
    else:
        sh.line.fill.background()
    if rotation:
        sh.rotation = rotation
    sh.shadow.inherit = False
    return sh


def add_text(slide, left, top, width, height, text, font_size=14, bold=False,
             color=RGBColor(0x1A, 0x22, 0x33), font_name="微软雅黑",
             align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP, rotation=0.0,
             line_spacing=1.18, margin=(0.05, 0.05, 0.03, 0.03)):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(margin[0])
    tf.margin_right = Inches(margin[1])
    tf.margin_top = Inches(margin[2])
    tf.margin_bottom = Inches(margin[3])

    lines = str(text).split("\n")
    for idx, line in enumerate(lines):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        if idx > 0:
            p.space_before = Pt(3)
        run = p.add_run()
        run.text = line
        run.font.name = font_name
        run.font.size = Pt(font_size)
        run.font.bold = bold
        run.font.color.rgb = color
    if rotation:
        tb.rotation = rotation
    return tb


def add_styled_card(slide, th: Theme, left, top, width, height, fill=None, border=None):
    shapes = []
    bg = fill or th.card_bg
    bd = border or th.card_border
    if th.hard_shadow:
        shapes.append(add_rect(slide, left + 0.05, top + 0.05, width, height, th.secondary,
                               border_color=None, rounded=th.rounded))
    shapes.append(add_rect(slide, left, top, width, height, bg, border_color=bd,
                           border_pt=th.border_pt, rounded=th.rounded))
    return shapes


def add_section_header(slide, th: Theme, left, top, width, title, eng_tag="", compact: bool = False):
    shapes = []
    h = 0.44 if compact else 0.56
    title_pt = 18 if compact else 21
    gap = 0.10 if compact else 0.16
    if th.preset == "comic_pop":
        shapes.append(add_rect(slide, left + 0.05, top + 0.05, width, h, th.primary, rotation=th.tilt))
        shapes.append(add_rect(slide, left, top, width, h, th.secondary, border_color=th.white,
                               border_pt=1.25, rotation=th.tilt))
        shapes.append(add_rect(slide, left + 0.08, top + 0.08, 0.09, h - 0.16, th.accent, rotation=th.tilt))
        shapes.append(add_text(slide, left + 0.24, top + 0.02, width - 0.34, h - 0.04, title,
                               font_size=title_pt, bold=True, color=th.white, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, rotation=th.tilt, margin=(0.02, 0.02, 0, 0)))
        if eng_tag:
            tw = min(width * 0.45, max(1.3, len(eng_tag) * 0.095 + 0.28))
            shapes.append(add_rect(slide, left + width - tw - 0.06, top - 0.13, tw, 0.21, th.primary,
                                   border_color=th.secondary, border_pt=1.0, rotation=th.tilt))
            shapes.append(add_text(slide, left + width - tw - 0.06, top - 0.14, tw, 0.21, eng_tag,
                                   font_size=8.0, bold=True, color=th.white, font_name=th.font_en,
                                   align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, rotation=th.tilt, margin=(0, 0, 0, 0)))
    elif th.preset == "anime_clean":
        shapes.append(add_rect(slide, left, top + 0.04, 0.09, h - 0.08, th.primary, rounded=True))
        shapes.append(add_text(slide, left + 0.16, top, width * 0.70, h, title,
                               font_size=title_pt + 1, bold=True, color=th.secondary, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, margin=(0.02, 0.02, 0, 0)))
        if eng_tag:
            shapes.append(add_text(slide, left + width * 0.66, top + 0.04, width * 0.34, h - 0.08, eng_tag,
                                   font_size=9.0, bold=True, color=th.primary, font_name=th.font_en,
                                   align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0.02, 0, 0)))
        shapes.append(add_rect(slide, left, top + h + 0.02, width, 0.025, th.card_border))
        shapes.append(add_rect(slide, left, top + h + 0.02, min(1.4, width * 0.28), 0.025, th.primary))
    elif th.preset == "cyber_neon":
        shapes.append(add_rect(slide, left, top, width, h, th.secondary, border_color=th.primary,
                               border_pt=1.25, rounded=True))
        shapes.append(add_rect(slide, left + 0.08, top + 0.10, 0.08, h - 0.20, th.accent))
        shapes.append(add_text(slide, left + 0.22, top + 0.02, width * 0.68, h - 0.04, title,
                               font_size=title_pt - 1, bold=True, color=th.dark_ink, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, margin=(0.02, 0.02, 0, 0)))
        if eng_tag:
            shapes.append(add_text(slide, left + width * 0.66, top + 0.04, width * 0.30, h - 0.08, eng_tag,
                                   font_size=9.0, bold=True, color=th.primary, font_name=th.font_en,
                                   align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0.04, 0, 0)))
    elif th.preset == "guofeng_ink":
        shapes.append(add_rect(slide, left, top + 0.06, 0.11, h - 0.12, th.primary))
        shapes.append(add_text(slide, left + 0.18, top, width * 0.72, h, title,
                               font_size=title_pt + 1, bold=True, color=th.secondary, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, margin=(0.02, 0.02, 0, 0)))
        if eng_tag:
            shapes.append(add_text(slide, left + width * 0.68, top + 0.04, width * 0.32, h - 0.08, eng_tag,
                                   font_size=9.0, bold=False, color=th.accent, font_name=th.font_en,
                                   align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0.02, 0, 0)))
        shapes.append(add_rect(slide, left, top + h + 0.02, width, 0.025, th.accent))
    else:  # editorial_luxury
        shapes.append(add_text(slide, left, top - 0.02, width * 0.72, h, title,
                               font_size=title_pt + 1, bold=True, color=th.secondary, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, margin=(0, 0.02, 0, 0)))
        if eng_tag:
            shapes.append(add_text(slide, left + width * 0.68, top + 0.04, width * 0.32, h - 0.08, eng_tag,
                                   font_size=8.5, bold=True, color=th.accent, font_name=th.font_en,
                                   align=PP_ALIGN.RIGHT, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0.02, 0, 0)))
        shapes.append(add_rect(slide, left, top + h + 0.01, width, 0.025, th.card_border))
        shapes.append(add_rect(slide, left, top + h + 0.01, 0.95, 0.025, th.accent))
    return shapes, top + h + gap


def add_takeaway_bar(slide, th: Theme, left, top, width, height, text):
    shapes = []
    if th.hard_shadow:
        shapes.append(add_rect(slide, left + 0.04, top + 0.04, width, height, th.primary))
    bar_bg = th.secondary if th.preset != "anime_clean" else th.soft_tint
    bar_fg = th.white if th.preset != "anime_clean" else th.secondary
    bar_bd = th.white if th.preset == "comic_pop" else th.primary
    shapes.append(add_rect(slide, left, top, width, height, bar_bg, border_color=bar_bd,
                           border_pt=1.0, rounded=th.rounded))
    shapes.append(add_rect(slide, left, top, 0.11, height, th.accent if th.preset != "anime_clean" else th.primary))
    shapes.append(add_text(slide, left + 0.18, top + 0.02, width - 0.24, height - 0.04, text,
                           font_size=11.5, bold=True, color=bar_fg, font_name=th.font_cn,
                           valign=MSO_ANCHOR.MIDDLE, line_spacing=1.15, margin=(0.02, 0.02, 0, 0)))
    return shapes


def set_slide_timing_native(slide, video_shape_id, animated_groups,
                            base_delay_ms=1900, step_ms=70, anim_dur_ms=280):
    sld = slide._element
    old_timing = sld.find(_p("timing"))
    if old_timing is not None:
        sld.remove(old_timing)
    old_trans = sld.find(_p("transition"))
    if old_trans is not None:
        sld.remove(old_trans)

    if video_shape_id is None and not animated_groups:
        return

    timing = etree.SubElement(sld, _p("timing"))
    tnLst = etree.SubElement(timing, _p("tnLst"))
    root_par = etree.SubElement(tnLst, _p("par"))
    root_cTn = etree.SubElement(root_par, _p("cTn"), id="1", dur="indefinite",
                                restart="never", nodeType="tmRoot")
    root_child = etree.SubElement(root_cTn, _p("childTnLst"))

    nid = [2]
    def next_id():
        val = str(nid[0])
        nid[0] += 1
        return val

    main_seq = etree.SubElement(root_child, _p("seq"), concurrent="1", nextAc="seek")
    seq_id = next_id()
    seq_cTn = etree.SubElement(main_seq, _p("cTn"), id=seq_id, dur="indefinite", nodeType="mainSeq")
    seq_child = etree.SubElement(seq_cTn, _p("childTnLst"))

    outer_par = etree.SubElement(seq_child, _p("par"))
    outer_cTn = etree.SubElement(outer_par, _p("cTn"), id=next_id(), fill="hold", restart="never")
    outer_st = etree.SubElement(outer_cTn, _p("stCondLst"))
    c_begin = etree.SubElement(outer_st, _p("cond"), evt="onBegin", delay="0")
    etree.SubElement(c_begin, _p("tn"), val=seq_id)
    outer_child = etree.SubElement(outer_cTn, _p("childTnLst"))

    inner_par = etree.SubElement(outer_child, _p("par"))
    inner_cTn = etree.SubElement(inner_par, _p("cTn"), id=next_id(), fill="hold", restart="never")
    inner_st = etree.SubElement(inner_cTn, _p("stCondLst"))
    etree.SubElement(inner_st, _p("cond"), delay="0")
    inner_child = etree.SubElement(inner_cTn, _p("childTnLst"))

    if video_shape_id is not None:
        v_par = etree.SubElement(inner_child, _p("par"))
        v_cTn = etree.SubElement(
            v_par, _p("cTn"), id=next_id(),
            presetID="1", presetClass="mediacall", presetSubtype="0",
            fill="hold", restart="never", nodeType="withEffect",
        )
        v_st = etree.SubElement(v_cTn, _p("stCondLst"))
        etree.SubElement(v_st, _p("cond"), delay="0")
        v_ch = etree.SubElement(v_cTn, _p("childTnLst"))
        cmd = etree.SubElement(v_ch, _p("cmd"), type="call", cmd="playFrom(0.0)")
        cb = etree.SubElement(cmd, _p("cBhvr"))
        etree.SubElement(cb, _p("cTn"), id=next_id(), dur="1", fill="hold")
        tgt = etree.SubElement(cb, _p("tgtEl"))
        etree.SubElement(tgt, _p("spTgt"), spid=str(video_shape_id))

    all_bld_spids = []
    for g_idx, group in enumerate(animated_groups):
        delay = base_delay_ms + g_idx * step_ms
        for spid in group:
            all_bld_spids.append(spid)
            e_par = etree.SubElement(inner_child, _p("par"))
            e_cTn = etree.SubElement(
                e_par, _p("cTn"), id=next_id(),
                presetID="10", presetClass="entr", presetSubtype="0",
                fill="hold", grpId="0", nodeType="withEffect",
            )
            e_st = etree.SubElement(e_cTn, _p("stCondLst"))
            etree.SubElement(e_st, _p("cond"), delay=str(delay))
            e_ch = etree.SubElement(e_cTn, _p("childTnLst"))

            s_el = etree.SubElement(e_ch, _p("set"))
            s_cb = etree.SubElement(s_el, _p("cBhvr"))
            s_cTn = etree.SubElement(s_cb, _p("cTn"), id=next_id(), dur="1", fill="hold")
            s_st = etree.SubElement(s_cTn, _p("stCondLst"))
            etree.SubElement(s_st, _p("cond"), delay="0")
            s_tgt = etree.SubElement(s_cb, _p("tgtEl"))
            etree.SubElement(s_tgt, _p("spTgt"), spid=str(spid))
            attr_lst = etree.SubElement(s_cb, _p("attrNameLst"))
            attr = etree.SubElement(attr_lst, _p("attrName"))
            attr.text = "style.visibility"
            to = etree.SubElement(s_el, _p("to"))
            etree.SubElement(to, _p("strVal"), val="visible")

            eff = etree.SubElement(e_ch, _p("animEffect"), transition="in", filter="fade")
            eff_cb = etree.SubElement(eff, _p("cBhvr"))
            etree.SubElement(eff_cb, _p("cTn"), id=next_id(), dur=str(anim_dur_ms))
            eff_tgt = etree.SubElement(eff_cb, _p("tgtEl"))
            etree.SubElement(eff_tgt, _p("spTgt"), spid=str(spid))

    prev_lst = etree.SubElement(main_seq, _p("prevCondLst"))
    pc = etree.SubElement(prev_lst, _p("cond"), evt="onPrev", delay="0")
    etree.SubElement(etree.SubElement(pc, _p("tgtEl")), _p("sldTgt"))

    next_lst = etree.SubElement(main_seq, _p("nextCondLst"))
    nc = etree.SubElement(next_lst, _p("cond"), evt="onNext", delay="0")
    etree.SubElement(etree.SubElement(nc, _p("tgtEl")), _p("sldTgt"))

    if video_shape_id is not None:
        vid_node = etree.SubElement(root_child, _p("video"))
        cmedia = etree.SubElement(vid_node, _p("cMediaNode"), mute="1", vol="0")
        vcTn = etree.SubElement(cmedia, _p("cTn"), id=next_id(), fill="hold", display="0")
        vst = etree.SubElement(vcTn, _p("stCondLst"))
        etree.SubElement(vst, _p("cond"), delay="indefinite")
        etree.SubElement(etree.SubElement(cmedia, _p("tgtEl")), _p("spTgt"), spid=str(video_shape_id))

    if all_bld_spids:
        bldLst = etree.SubElement(timing, _p("bldLst"))
        for spid in all_bld_spids:
            etree.SubElement(bldLst, _p("bldP"), spid=str(spid), grpId="0")


_PPTX_NATIVE_FORMATS = {"PNG", "JPEG", "BMP", "GIF", "TIFF", "WMF"}


def _pptx_safe_image(path: str, img_cache: dict, tmp_dir: str) -> str:
    """Ensure image is in a python-pptx supported format (converts WEBP / exotic formats to temp PNG)."""
    abs_p = os.path.abspath(path)
    if abs_p in img_cache:
        return img_cache[abs_p]
    try:
        with PILImage.open(abs_p) as im:
            fmt = (im.format or "").upper()
            if fmt in _PPTX_NATIVE_FORMATS:
                img_cache[abs_p] = abs_p
                return abs_p
            out_p = os.path.join(tmp_dir, f"img_{len(img_cache):03d}.png")
            im.convert("RGBA" if "A" in im.getbands() else "RGB").save(out_p, format="PNG")
            img_cache[abs_p] = out_p
            return out_p
    except Exception:
        img_cache[abs_p] = abs_p
        return abs_p


def _resolve_static_kf(static_kf: str, spec_slide: dict, safe_boxes: dict, clips_meta: dict) -> str:
    """Resolve static_kf whether caller passed 'KF1', 'KF1.png', original filename, or absolute path."""
    if os.path.isabs(static_kf) and os.path.isfile(static_kf):
        return static_kf
    if static_kf in safe_boxes and os.path.isfile(safe_boxes[static_kf].get("path", "")):
        return safe_boxes[static_kf]["path"]
    stem = Path(static_kf).stem
    if stem in safe_boxes and os.path.isfile(safe_boxes[stem].get("path", "")):
        return safe_boxes[stem]["path"]
    kf_key = spec_slide.get("kf_key")
    if kf_key and kf_key in safe_boxes and os.path.isfile(safe_boxes[kf_key].get("path", "")):
        return safe_boxes[kf_key]["path"]
    for info in (clips_meta or {}).values():
        if not isinstance(info, dict):
            continue
        if info.get("start_kf_key") in (static_kf, stem, kf_key) and os.path.isfile(info.get("start_kf", "")):
            return info["start_kf"]
        if info.get("end_kf_key") in (static_kf, stem, kf_key) and os.path.isfile(info.get("end_kf", "")):
            return info["end_kf"]
    if os.path.isfile(static_kf):
        return static_kf
    raise FileNotFoundError(f"Slide {spec_slide.get('id')} cannot resolve static_kf '{static_kf}'")


def add_background(prs, slide, spec_slide, clips_meta, safe_boxes, static_qa=False,
                   wps_fallback=False, img_cache=None, tmp_dir=None):
    img_cache = img_cache if img_cache is not None else {}
    static_kf = spec_slide.get("static_kf")
    clip_tag = spec_slide.get("clip")
    if static_kf:
        kf_path = _resolve_static_kf(static_kf, spec_slide, safe_boxes, clips_meta)
        if tmp_dir:
            kf_path = _pptx_safe_image(kf_path, img_cache, tmp_dir)
        slide.shapes.add_picture(kf_path, 0, 0, prs.slide_width, prs.slide_height)
        return None, 0

    if not clip_tag or clip_tag not in clips_meta:
        raise ValueError(f"Slide {spec_slide.get('id')} references missing clip '{clip_tag}'")

    info = clips_meta[clip_tag]
    if static_qa:
        end_img = _pptx_safe_image(info["end_kf"], img_cache, tmp_dir) if tmp_dir else info["end_kf"]
        slide.shapes.add_picture(end_img, 0, 0, prs.slide_width, prs.slide_height)
        return None, 0

    start_img = _pptx_safe_image(info["start_kf"], img_cache, tmp_dir) if tmp_dir else info["start_kf"]
    if wps_fallback:
        pic = slide.shapes.add_picture(start_img, 0, 0, prs.slide_width, prs.slide_height)
        pic.name = "WPS防黑闪底图"

    movie = slide.shapes.add_movie(
        info["path"], 0, 0, prs.slide_width, prs.slide_height,
        poster_frame_image=start_img, mime_type="video/mp4",
    )
    movie.name = f"转场视频_{clip_tag}"
    for hl in movie._element.xpath('.//a:hlinkClick[@action="ppaction://media"]'):
        hl.getparent().remove(hl)

    # Layer 2: 99% transparent solid-fill shield (NEVER noFill!)
    shield = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
    shield.name = "防误触盾牌"
    shield.fill.solid()
    shield.fill.fore_color.rgb = RGBColor(0x00, 0x00, 0x00)
    shield.line.fill.background()
    shield.shadow.inherit = False
    srgb = shield._element.xpath(".//p:spPr/a:solidFill/a:srgbClr")[0]
    etree.SubElement(srgb, f"{{{A_NS}}}alpha", val="1")

    delay_ms = int(spec_slide.get("delay_ms", info.get("text_delay_ms", 1900)))
    return movie.shape_id, delay_ms


def resolve_safe_box(spec_slide: dict, safe_boxes: dict):
    if spec_slide.get("safe_box"):
        return [float(x) for x in spec_slide["safe_box"]]
    kf_key = spec_slide.get("kf_key")
    if kf_key and kf_key in safe_boxes:
        return [float(x) for x in safe_boxes[kf_key]["safe_box"]]
    if spec_slide.get("layout") == "cover":
        return [1.80, 5.15, 9.73, 2.05]
    return [1.20, 1.00, 6.40, 5.50]


def gids(shapes):
    return [s.shape_id for s in shapes]


# ==============================================================================
# 12 UNIVERSAL RESPONSIVE NATIVE EDITABLE LAYOUTS
# ==============================================================================

def render_cover(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    groups = []

    if sdef.get("badge"):
        bw_badge = min(4.2, max(2.2, len(sdef["badge"]) * 0.13 + 0.5))
        b_sh = [
            add_rect(slide, 0.45, 0.35, bw_badge, 0.40, th.secondary, border_color=th.white,
                     border_pt=1.25, rounded=th.rounded, rotation=th.tilt),
            add_text(slide, 0.48, 0.36, bw_badge - 0.06, 0.38, sdef["badge"],
                     font_size=11.5, bold=True, color=th.accent if th.preset == "comic_pop" else th.white,
                     font_name=th.font_cn, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
                     rotation=th.tilt, margin=(0, 0, 0, 0)),
        ]
        groups.append(gids(b_sh))

    title_h = min(1.18, bh * 0.56)
    bar_sh = []
    if th.hard_shadow:
        bar_sh.append(add_rect(slide, bx + 0.10, by + 0.10, bw, title_h, th.primary,
                               border_color=th.white, border_pt=2.0, rotation=th.tilt))
    bar_bg = th.secondary if th.preset != "anime_clean" else th.white
    bar_fg = th.white if th.preset != "anime_clean" else th.secondary
    bar_bd = th.white if th.preset == "comic_pop" else th.primary
    bar_sh.append(add_rect(slide, bx, by, bw, title_h, bar_bg, border_color=bar_bd,
                           border_pt=2.0, rounded=th.rounded, rotation=th.tilt))
    bar_sh.append(add_rect(slide, bx + 0.14, by + 0.16, 0.12, title_h - 0.32, th.accent, rotation=th.tilt))
    bar_sh.append(add_text(slide, bx + 0.36, by + 0.04, bw - 0.72, title_h - 0.08,
                           sdef.get("main_title", "演示汇报模板"),
                           font_size=40 if len(sdef.get("main_title", "")) <= 10 else 32,
                           bold=True, color=bar_fg, font_name=th.font_cn,
                           align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
                           rotation=th.tilt, margin=(0, 0, 0, 0)))
    groups.append(gids(bar_sh))

    sub_txt = sdef.get("subtitle", "")
    if sdef.get("meta_line"):
        sub_txt = f"{sub_txt}   |   {sdef['meta_line']}" if sub_txt else sdef["meta_line"]
    if sub_txt:
        sub_y = by + title_h + 0.16
        sub_h = min(0.50, max(0.38, bh - title_h - 0.20))
        sub_w = bw * 0.86
        sub_x = bx + (bw - sub_w) / 2.0
        sub_sh = [
            add_rect(slide, sub_x, sub_y, sub_w, sub_h, th.card_bg, border_color=th.card_border,
                     border_pt=1.5, rounded=th.rounded, rotation=th.tilt * 0.5),
            add_text(slide, sub_x + 0.12, sub_y + 0.02, sub_w - 0.24, sub_h - 0.04, sub_txt,
                     font_size=13, bold=True, color=th.dark_ink, font_name=th.font_cn,
                     align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, rotation=th.tilt * 0.5, margin=(0, 0, 0, 0)),
        ]
        groups.append(gids(sub_sh))
    return groups


def render_toc(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    groups = []
    hdr, cy = add_section_header(slide, th, bx, by, bw, sdef.get("title", "内容导览"), sdef.get("eng_tag", "OUTLINE"))
    groups.append(gids(hdr))

    items = sdef.get("items", [])[:6]
    n = max(1, len(items))
    avail_h = (by + bh) - cy
    cols = 2 if (bw >= 4.4 and n >= 3) else 1
    rows = (n + cols - 1) // cols
    gx = 0.20 if cols == 2 else 0.0
    gy = 0.18
    cw = (bw - gx * (cols - 1)) / cols
    ch = (avail_h - gy * (rows - 1)) / rows

    for idx, item in enumerate(items):
        r, c = divmod(idx, cols)
        x = bx + c * (cw + gx)
        y = cy + r * (ch + gy)
        sh = add_styled_card(slide, th, x, y, cw, ch)
        pill_w = 0.56
        sh.append(add_rect(slide, x + 0.14, y + 0.14, pill_w, 0.34, th.primary, rounded=th.rounded))
        sh.append(add_text(slide, x + 0.14, y + 0.14, pill_w, 0.34, str(item.get("num", f"0{idx+1}")),
                           font_size=12, bold=True, color=th.badge_text, font_name=th.font_en,
                           align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        sh.append(add_text(slide, x + 0.78, y + 0.13, cw - 0.90, 0.38, item.get("title", ""),
                           font_size=14.5 if ch >= 1.4 else 13, bold=True, color=th.dark_ink,
                           font_name=th.font_cn, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        if item.get("desc"):
            sh.append(add_text(slide, x + 0.14, y + 0.56, cw - 0.28, max(0.35, ch - 0.66), item["desc"],
                               font_size=11.5, color=th.muted_ink, font_name=th.font_cn,
                               line_spacing=1.22, margin=(0.02, 0.02, 0.02, 0.02)))
        groups.append(gids(sh))
    return groups


def render_chapter(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    groups = []
    cy = by + bh * 0.14

    num_txt = sdef.get("chapter_num", "PART 01")
    pw = min(bw * 0.55, max(1.6, len(num_txt) * 0.16 + 0.4))
    p_sh = [
        add_rect(slide, bx, cy, pw, 0.44, th.primary, rounded=th.rounded, rotation=th.tilt),
        add_text(slide, bx + 0.04, cy + 0.01, pw - 0.08, 0.42, num_txt,
                 font_size=15, bold=True, color=th.badge_text, font_name=th.font_en,
                 align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, rotation=th.tilt, margin=(0, 0, 0, 0)),
    ]
    groups.append(gids(p_sh))

    cy += 0.62
    t_sh = [
        add_text(slide, bx, cy, bw, 0.85, sdef.get("chapter_title", sdef.get("title", "章节标题")),
                 font_size=30 if bw >= 4.6 else 25, bold=True, color=th.heading_ink,
                 font_name=th.font_cn, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)),
        add_rect(slide, bx, cy + 0.90, min(2.2, bw * 0.42), 0.07, th.accent),
    ]
    groups.append(gids(t_sh))

    cy += 1.15
    if sdef.get("chapter_subtitle"):
        sub_sh = add_styled_card(slide, th, bx, cy, bw, 0.88, fill=th.soft_tint)
        sub_sh.append(add_text(slide, bx + 0.16, cy + 0.08, bw - 0.32, 0.72, sdef["chapter_subtitle"],
                               font_size=13.5, color=th.dark_ink, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, line_spacing=1.25))
        groups.append(gids(sub_sh))
        cy += 1.06

    bullets = sdef.get("bullets", [])
    if bullets:
        rem_h = max(0.8, (by + bh) - cy)
        b_sh = add_styled_card(slide, th, bx, cy, bw, min(rem_h, 0.48 * len(bullets) + 0.35))
        body = "\n".join([f"▪  {b}" for b in bullets])
        b_sh.append(add_text(slide, bx + 0.16, cy + 0.10, bw - 0.32, min(rem_h, 0.48 * len(bullets) + 0.18),
                             body, font_size=12.5, color=th.dark_ink, font_name=th.font_cn,
                             valign=MSO_ANCHOR.MIDDLE, line_spacing=1.35))
        groups.append(gids(b_sh))
    return groups


def render_cards_grid(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    groups = []
    hdr, cy = add_section_header(slide, th, bx, by, bw, sdef.get("title", "核心要点"), sdef.get("eng_tag", "INSIGHTS"))
    groups.append(gids(hdr))

    has_tk = bool(sdef.get("takeaway"))
    tk_h = 0.56 if has_tk else 0.0
    avail_h = (by + bh) - cy - (tk_h + 0.16 if has_tk else 0.0)

    cards = sdef.get("cards", [])[:6]
    n = max(1, len(cards))
    cols = int(sdef.get("columns") or (2 if (bw >= 4.6 and n >= 4) else 1))
    rows = (n + cols - 1) // cols
    gx = 0.20 if cols > 1 else 0.0
    gy = 0.16
    cw = (bw - gx * (cols - 1)) / cols
    ch = (avail_h - gy * (rows - 1)) / rows

    for idx, card in enumerate(cards):
        r, c = divmod(idx, cols)
        x = bx + c * (cw + gx)
        y = cy + r * (ch + gy)
        sh = add_styled_card(slide, th, x, y, cw, ch)
        sh.append(add_rect(slide, x, y, 0.08, ch, th.primary if idx % 2 == 0 else th.accent))
        tag = str(card.get("tag", f"0{idx+1}"))
        sh.append(add_text(slide, x + 0.18, y + 0.10, cw - 0.28, 0.34,
                           f"{tag}  {card.get('title', '')}",
                           font_size=14 if ch >= 1.25 else 12.5, bold=True, color=th.heading_ink,
                           font_name=th.font_cn, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        sh.append(add_text(slide, x + 0.18, y + 0.44, cw - 0.30, max(0.32, ch - 0.52),
                           card.get("body", ""),
                           font_size=11.5 if ch >= 1.25 else 10.5, color=th.muted_ink,
                           font_name=th.font_cn, line_spacing=1.22, margin=(0, 0, 0, 0)))
        groups.append(gids(sh))

    if has_tk:
        groups.append(gids(add_takeaway_bar(slide, th, bx, by + bh - tk_h, bw, tk_h, sdef["takeaway"])))
    return groups


def render_comparison(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    compact = bh < 3.8
    groups = []
    hdr, cy = add_section_header(slide, th, bx, by, bw, sdef.get("title", "方案对比"), sdef.get("eng_tag", "COMPARE"), compact=compact)
    groups.append(gids(hdr))

    has_tk = bool(sdef.get("takeaway"))
    tk_h = (0.42 if compact else 0.54) if has_tk else 0.0
    avail_h = (by + bh) - cy - (tk_h + 0.12 if has_tk else 0.0)

    gx = 0.20
    cw = (bw - gx) / 2.0
    hdr_h = 0.38 if compact else 0.46
    for idx, (key, col_color) in enumerate([("left_col", th.muted_ink), ("right_col", th.primary)]):
        col = sdef.get(key, {})
        x = bx + idx * (cw + gx)
        sh = add_styled_card(slide, th, x, cy, cw, avail_h)
        sh.append(add_rect(slide, x, cy, cw, hdr_h, col_color, rounded=False))
        sh.append(add_text(slide, x + 0.10, cy + 0.01, cw - 0.20, hdr_h - 0.02, col.get("header", ""),
                           font_size=12.5 if compact else 14, bold=True,
                           color=th.badge_text if idx == 1 else th.white, font_name=th.font_cn,
                           align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        pts = col.get("points", [])
        body = "\n".join([f"•  {pt}" for pt in pts])
        sh.append(add_text(slide, x + 0.12, cy + hdr_h + 0.08, cw - 0.24, max(0.5, avail_h - hdr_h - 0.14), body,
                           font_size=10.5 if compact else 12, color=th.dark_ink, font_name=th.font_cn,
                           line_spacing=1.18 if compact else 1.30, margin=(0.02, 0.02, 0.02, 0.02)))
        groups.append(gids(sh))

    if has_tk:
        groups.append(gids(add_takeaway_bar(slide, th, bx, by + bh - tk_h, bw, tk_h, sdef["takeaway"])))
    return groups


def render_metrics_kpis(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    groups = []
    hdr, cy = add_section_header(slide, th, bx, by, bw, sdef.get("title", "核心指标"), sdef.get("eng_tag", "METRICS"))
    groups.append(gids(hdr))

    kpis = sdef.get("kpis", [])[:4]
    n = max(1, len(kpis))
    summary = sdef.get("summary_points", [])
    avail_h = (by + bh) - cy
    kpi_h = avail_h * (0.52 if summary else 0.96)
    gx = 0.18
    cw = (bw - gx * (n - 1)) / n

    for idx, k in enumerate(kpis):
        x = bx + idx * (cw + gx)
        sh = add_styled_card(slide, th, x, cy, cw, kpi_h)
        sh.append(add_rect(slide, x, cy, cw, 0.08, th.primary if idx % 2 == 0 else th.accent))
        sh.append(add_text(slide, x + 0.08, cy + 0.20, cw - 0.16, kpi_h * 0.45, str(k.get("value", "")),
                           font_size=26 if n <= 3 else 22, bold=True, color=th.primary,
                           font_name=th.font_en, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        sh.append(add_text(slide, x + 0.08, cy + kpi_h * 0.56, cw - 0.16, 0.34, str(k.get("label", "")),
                           font_size=12.5, bold=True, color=th.dark_ink, font_name=th.font_cn,
                           align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        if k.get("note"):
            sh.append(add_text(slide, x + 0.08, cy + kpi_h * 0.76, cw - 0.16, 0.32, str(k["note"]),
                               font_size=10.5, color=th.muted_ink, font_name=th.font_cn,
                               align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        groups.append(gids(sh))

    if summary:
        sy = cy + kpi_h + 0.20
        sh_sum = add_styled_card(slide, th, bx, sy, bw, (by + bh) - sy, fill=th.soft_tint)
        body = "\n".join([f"▸  {p}" for p in summary])
        sh_sum.append(add_text(slide, bx + 0.18, sy + 0.10, bw - 0.36, (by + bh) - sy - 0.20, body,
                               font_size=12, color=th.dark_ink, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, line_spacing=1.32))
        groups.append(gids(sh_sum))
    return groups


def render_chart(slide, th: Theme, sdef: dict, box, chart_kind="column"):
    bx, by, bw, bh = box
    compact = bh < 4.0
    groups = []
    hdr, cy = add_section_header(slide, th, bx, by, bw, sdef.get("title", "数据分析"), sdef.get("eng_tag", "DATA CHART"), compact=compact)
    groups.append(gids(hdr))

    has_tk = bool(sdef.get("takeaway"))
    tk_h = (0.42 if compact else 0.54) if has_tk else 0.0
    ch_h = (by + bh) - cy - (tk_h + 0.10 if has_tk else 0.0)

    card_sh = add_styled_card(slide, th, bx, cy, bw, ch_h)

    chart_data = CategoryChartData()
    chart_data.categories = sdef.get("categories", ["Q1", "Q2", "Q3", "Q4"])
    series_list = sdef.get("series", [{"name": "指标", "values": [42, 65, 78, 92]}])
    for ser in series_list:
        chart_data.add_series(str(ser["name"]), [float(v) for v in ser["values"]])

    xl_type = XL_CHART_TYPE.BAR_CLUSTERED if chart_kind == "bar" else XL_CHART_TYPE.COLUMN_CLUSTERED
    gframe = slide.shapes.add_chart(
        xl_type, Inches(bx + 0.08), Inches(cy + 0.04), Inches(bw - 0.16), Inches(ch_h - 0.08), chart_data
    )
    chart = gframe.chart
    # Only render redundant inner chart title when card is tall enough; saves vertical space for crisp tall bars!
    show_inner_title = bool(sdef.get("chart_title")) and (ch_h >= 2.8)
    chart.has_title = show_inner_title
    if show_inner_title:
        chart.chart_title.text_frame.text = sdef["chart_title"]
        for p in chart.chart_title.text_frame.paragraphs:
            p.font.name = th.font_cn
            p.font.size = Pt(11.5)
            p.font.bold = True
            p.font.color.rgb = th.dark_ink

    chart.has_legend = len(series_list) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.TOP if compact else XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.name = th.font_cn
        chart.legend.font.size = Pt(8.5 if compact else 10)
        chart.legend.font.color.rgb = th.muted_ink

    palette = [th.primary, th.accent, th.secondary, th.muted_ink]
    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.font.name = th.font_en
    plot.data_labels.font.size = Pt(8.5 if compact else 9.5)
    plot.data_labels.font.bold = True
    plot.data_labels.font.color.rgb = th.dark_ink
    try:
        plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    except Exception:
        pass

    for idx, ser in enumerate(plot.series):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = palette[idx % len(palette)]

    for axis in (chart.category_axis, chart.value_axis):
        axis.tick_labels.font.name = th.font_cn
        axis.tick_labels.font.size = Pt(8.5 if compact else 9.5)
        axis.tick_labels.font.color.rgb = th.muted_ink

    groups.append(gids(card_sh + [gframe]))

    if has_tk:
        groups.append(gids(add_takeaway_bar(slide, th, bx, by + bh - tk_h, bw, tk_h, sdef["takeaway"])))
    return groups


def render_table(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    compact = bh < 3.8
    groups = []
    hdr, cy = add_section_header(slide, th, bx, by, bw, sdef.get("title", "对比一览表"), sdef.get("eng_tag", "TABLE"), compact=compact)
    groups.append(gids(hdr))

    has_tk = bool(sdef.get("takeaway"))
    tk_h = (0.42 if compact else 0.54) if has_tk else 0.0
    tbl_h = (by + bh) - cy - (tk_h + 0.12 if has_tk else 0.0)

    headers = sdef.get("headers", ["维度", "现状", "优化方案"])
    rows = sdef.get("rows", [["示例项", "一般", "显著提升"]])
    n_rows = 1 + len(rows)
    n_cols = len(headers)
    row_h = tbl_h / max(1, n_rows)
    body_pt = 9.0 if row_h < 0.42 else 10.5
    hdr_pt = 10.0 if row_h < 0.42 else 11.5

    gframe = slide.shapes.add_table(n_rows, n_cols, Inches(bx), Inches(cy), Inches(bw), Inches(tbl_h))
    tbl = gframe.table
    for r_i in range(n_rows):
        tbl.rows[r_i].height = Inches(row_h)

    for c, htext in enumerate(headers):
        cell = tbl.cell(0, c)
        cell.margin_top = cell.margin_bottom = Inches(0.02)
        cell.margin_left = cell.margin_right = Inches(0.05)
        cell.fill.solid()
        cell.fill.fore_color.rgb = th.secondary
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = str(htext)
        r.font.name = th.font_cn
        r.font.size = Pt(hdr_pt)
        r.font.bold = True
        r.font.color.rgb = th.white

    for r_idx, row_vals in enumerate(rows, 1):
        bg = th.card_bg if r_idx % 2 == 1 else th.soft_tint
        for c_idx in range(n_cols):
            val = row_vals[c_idx] if c_idx < len(row_vals) else ""
            cell = tbl.cell(r_idx, c_idx)
            cell.margin_top = cell.margin_bottom = Inches(0.02)
            cell.margin_left = cell.margin_right = Inches(0.05)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if c_idx == 0 else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = str(val)
            r.font.name = th.font_cn
            r.font.size = Pt(body_pt)
            r.font.bold = (c_idx == 0)
            r.font.color.rgb = th.dark_ink

    groups.append([gframe.shape_id])
    if has_tk:
        groups.append(gids(add_takeaway_bar(slide, th, bx, by + bh - tk_h, bw, tk_h, sdef["takeaway"])))
    return groups


def render_quadrant(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    groups = []
    hdr, cy = add_section_header(slide, th, bx, by, bw, sdef.get("title", "四象限分析"), sdef.get("eng_tag", "MATRIX 2x2"))
    groups.append(gids(hdr))

    quads = sdef.get("quadrants", [])[:4]
    avail_h = (by + bh) - cy
    gx, gy = 0.18, 0.18
    cw = (bw - gx) / 2.0
    ch = (avail_h - gy) / 2.0
    accents = [th.primary, th.accent, th.secondary, th.muted_ink]

    for idx, q in enumerate(quads):
        r, c = divmod(idx, 2)
        x = bx + c * (cw + gx)
        y = cy + r * (ch + gy)
        sh = add_styled_card(slide, th, x, y, cw, ch)
        sh.append(add_rect(slide, x, y, cw, 0.36, accents[idx % 4]))
        sh.append(add_text(slide, x + 0.10, y + 0.01, cw - 0.20, 0.34,
                           f"{q.get('tag', '')}  {q.get('title', '')}".strip(),
                           font_size=12, bold=True, color=th.white, font_name=th.font_cn,
                           valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        sh.append(add_text(slide, x + 0.12, y + 0.44, cw - 0.24, max(0.25, ch - 0.52), q.get("body", ""),
                           font_size=11, color=th.dark_ink, font_name=th.font_cn, line_spacing=1.22))
        groups.append(gids(sh))
    return groups


def render_timeline(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    compact = bh < 3.8
    groups = []
    hdr, cy = add_section_header(slide, th, bx, by, bw, sdef.get("title", "行动路线图"), sdef.get("eng_tag", "ROADMAP"), compact=compact)
    groups.append(gids(hdr))

    has_tk = bool(sdef.get("takeaway"))
    tk_h = (0.42 if compact else 0.54) if has_tk else 0.0
    avail_h = (by + bh) - cy - (tk_h + 0.12 if has_tk else 0.0)

    steps = sdef.get("steps", [])[:5]
    n = max(1, len(steps))
    if bw >= 5.8 and n <= 4:
        # Horizontal milestone cards with connecting bar
        line_y = cy + 0.24
        groups.append([add_rect(slide, bx + 0.30, line_y, bw - 0.60, 0.05, th.card_border).shape_id])
        gx = 0.16
        cw = (bw - gx * (n - 1)) / n
        for idx, st in enumerate(steps):
            x = bx + idx * (cw + gx)
            sh = [
                add_rect(slide, x + cw * 0.20, cy + 0.06, cw * 0.60, 0.38,
                         th.primary if idx % 2 == 0 else th.accent, rounded=th.rounded),
                add_text(slide, x + cw * 0.20, cy + 0.06, cw * 0.60, 0.38, st.get("phase", f"STEP {idx+1}"),
                         font_size=11, bold=True, color=th.badge_text, font_name=th.font_en,
                         align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)),
            ]
            sh += add_styled_card(slide, th, x, cy + 0.58, cw, max(0.60, avail_h - 0.62))
            sh.append(add_text(slide, x + 0.10, cy + 0.68, cw - 0.20, 0.42, st.get("title", ""),
                               font_size=13, bold=True, color=th.heading_ink, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
            sh.append(add_text(slide, x + 0.10, cy + 1.12, cw - 0.20, max(0.25, avail_h - 1.24), st.get("desc", ""),
                               font_size=11, color=th.muted_ink, font_name=th.font_cn, line_spacing=1.22))
            groups.append(gids(sh))
    else:
        # Clean vertical timeline
        gy = 0.14
        rh = (avail_h - gy * (n - 1)) / n
        for idx, st in enumerate(steps):
            y = cy + idx * (rh + gy)
            sh = add_styled_card(slide, th, bx, y, bw, rh)
            pw = min(1.35, bw * 0.24)
            sh.append(add_rect(slide, bx, y, pw, rh, th.primary if idx % 2 == 0 else th.accent))
            sh.append(add_text(slide, bx + 0.04, y + 0.04, pw - 0.08, rh - 0.08, st.get("phase", f"0{idx+1}"),
                               font_size=11.5, bold=True, color=th.badge_text, font_name=th.font_en,
                               align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
            sh.append(add_text(slide, bx + pw + 0.14, y + 0.06, bw - pw - 0.24, 0.34, st.get("title", ""),
                               font_size=13, bold=True, color=th.heading_ink, font_name=th.font_cn,
                               valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
            sh.append(add_text(slide, bx + pw + 0.14, y + 0.38, bw - pw - 0.24, max(0.30, rh - 0.44), st.get("desc", ""),
                               font_size=11, color=th.muted_ink, font_name=th.font_cn, line_spacing=1.18))
            groups.append(gids(sh))

    if has_tk:
        groups.append(gids(add_takeaway_bar(slide, th, bx, by + bh - tk_h, bw, tk_h, sdef["takeaway"])))
    return groups


def render_ending(slide, th: Theme, sdef: dict, box):
    bx, by, bw, bh = box
    groups = []
    cy = by + bh * 0.22

    main_sh = [
        add_rect(slide, bx + bw * 0.35, cy - 0.20, bw * 0.30, 0.07, th.accent),
        add_text(slide, bx, cy, bw, 0.95, sdef.get("main_title", "感谢观看与聆听"),
                 font_size=36 if bw >= 5.0 else 28, bold=True, color=th.heading_ink,
                 font_name=th.font_cn, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE),
        add_text(slide, bx, cy + 0.96, bw, 0.46, sdef.get("subtitle", "THANK YOU FOR WATCHING"),
                 font_size=14, bold=True, color=th.primary, font_name=th.font_en,
                 align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE),
    ]
    groups.append(gids(main_sh))

    tags = sdef.get("contact_tags", [])
    if tags:
        ty = cy + 1.68
        n = len(tags)
        gx = 0.16
        tw = min(2.6, (bw - gx * (n - 1)) / n)
        total_w = tw * n + gx * (n - 1)
        sx = bx + (bw - total_w) / 2.0
        tag_sh = []
        for idx, t in enumerate(tags):
            tx = sx + idx * (tw + gx)
            tag_sh.append(add_rect(slide, tx, ty, tw, 0.44, th.secondary, border_color=th.primary,
                                   border_pt=1.0, rounded=th.rounded))
            tag_sh.append(add_text(slide, tx + 0.06, ty + 0.02, tw - 0.12, 0.40, str(t),
                                   font_size=11.5, bold=True, color=th.white, font_name=th.font_cn,
                                   align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, margin=(0, 0, 0, 0)))
        groups.append(gids(tag_sh))
    return groups


LAYOUT_RENDERERS = {
    "cover": render_cover,
    "toc": render_toc,
    "chapter": render_chapter,
    "cards_grid": render_cards_grid,
    "comparison": render_comparison,
    "metrics_kpis": render_metrics_kpis,
    "chart_column": lambda s, th, sd, b: render_chart(s, th, sd, b, "column"),
    "chart_bar": lambda s, th, sd, b: render_chart(s, th, sd, b, "bar"),
    "table": render_table,
    "quadrant": render_quadrant,
    "timeline": render_timeline,
    "ending": render_ending,
}


def build_deck(spec: dict, clips_meta: dict, safe_boxes: dict, out_path: str,
               static_qa: bool = False, wps_fallback: bool = False):
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    th = Theme(spec.get("theme", {}))

    with tempfile.TemporaryDirectory(prefix="motion_pptx_img_") as tmp_dir:
        img_cache = {}
        for idx, sdef in enumerate(spec.get("slides", []), 1):
            slide = prs.slides.add_slide(prs.slide_layouts[6])
            vid_id, delay_ms = add_background(
                prs, slide, sdef, clips_meta, safe_boxes,
                static_qa=static_qa, wps_fallback=wps_fallback,
                img_cache=img_cache, tmp_dir=tmp_dir,
            )
            box = resolve_safe_box(sdef, safe_boxes)
            layout = sdef.get("layout", "cards_grid")
            renderer = LAYOUT_RENDERERS.get(layout, render_cards_grid)
            groups = renderer(slide, th, sdef, box)

            if not static_qa and vid_id is not None:
                set_slide_timing_native(slide, vid_id, groups, base_delay_ms=delay_ms, step_ms=70, anim_dur_ms=280)

        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        prs.save(out_path)
    tag = "STATIC QA" if static_qa else "MOTION PPTX"
    print(f"[{tag}] Saved {len(prs.slides)} slides -> {out_path} ({os.path.getsize(out_path)/1024/1024:.2f} MB)")


def main():
    ap = argparse.ArgumentParser(description="Build theme-adaptive AI motion PPTX from deck_spec.json.")
    ap.add_argument("--spec", required=True, help="Path to deck_spec.json")
    ap.add_argument("--clips-meta", required=True, help="Path to clips_meta.json from prepare_videos.py")
    ap.add_argument("--safe-boxes", required=True, help="Path to safe_boxes.json from detect_safe_boxes.py")
    ap.add_argument("--out", required=True, help="Output .pptx file path")
    ap.add_argument("--static-qa", default=None, help="Optional output path for static-background QA .pptx")
    ap.add_argument("--wps-fallback", action="store_true", help="Also place static start_kf beneath video for older WPS builds")
    args = ap.parse_args()

    with open(args.spec, "r", encoding="utf-8") as f:
        spec = json.load(f)
    with open(args.clips_meta, "r", encoding="utf-8") as f:
        clips_meta = json.load(f)
    with open(args.safe_boxes, "r", encoding="utf-8") as f:
        safe_boxes = json.load(f)

    build_deck(spec, clips_meta, safe_boxes, args.out, static_qa=False, wps_fallback=args.wps_fallback)
    if args.static_qa:
        build_deck(spec, clips_meta, safe_boxes, args.static_qa, static_qa=True, wps_fallback=False)


if __name__ == "__main__":
    main()
