"""
Tunable Constants:
- WIDTH, HEIGHT: Canvas dimensions in pixels (1200 x 720)
- FPS: Frames per second (30)
- DURATION: Loop duration in seconds (10.0)
- BG_COLOR: Base background hex (#0B0F14)
- GRID_COLOR: Dot grid hex (#1A2230), GRID_SPACING = 24 px
- NODE_FILL: Idle node interior fill (#111821)
- NODE_STROKE: Idle node & edge stroke (#2A3646)
- TITLE_IDLE: Idle node title color (#C9D4E0)
- SUBTITLE_IDLE: Idle node subtitle color (#6B7A8C)
- LABEL_COLOR: Edge label color (#4B5A6C)
- CYAN: Active node / packet color (#22D3EE)
- VIOLET: Gate diamond stroke / pulse color (#C084FC)
- AMBER: Fail path / retry loop color (#F5A524)
- NEON_GREEN: Verified path / equivalent badge color (#39FF88)
- MAX_FILE_BYTES: Target ceiling under 6 MB (6_000_000)
"""

import math
import os
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# --- Tunable Constants ---
WIDTH = 1200
HEIGHT = 720
FPS = 25
DURATION = 10.0
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "isomin_workflow.gif")
MAX_FILE_BYTES = 6_000_000

BG_HEX = "#0B0F14"
GRID_HEX = "#1A2230"
GRID_SPACING = 24

NODE_FILL_HEX = "#111821"
NODE_STROKE_HEX = "#2A3646"
TITLE_IDLE_HEX = "#C9D4E0"
SUBTITLE_IDLE_HEX = "#6B7A8C"
LABEL_HEX = "#4B5A6C"

CYAN_HEX = "#22D3EE"
VIOLET_HEX = "#C084FC"
AMBER_HEX = "#F5A524"
NEON_GREEN_HEX = "#39FF88"
WHITE_HEX = "#FFFFFF"

TITLE_FONT_SIZE = 18
SUBTITLE_FONT_SIZE = 13
LABEL_FONT_SIZE = 11
TAGLINE_FONT_SIZE = 16
BADGE_FONT_SIZE = 12
LEGEND_FONT_SIZE = 12


def hex_to_rgb(h: str) -> Tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


def lerp_color(
    c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float
) -> Tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def ease_io(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def load_mono_font(size: int, bold: bool = False, italic: bool = False) -> ImageFont.ImageFont:
    candidates = []
    if italic:
        candidates.extend([
            "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Italic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Oblique.ttf",
        ])
    elif bold:
        candidates.extend([
            "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        ])
    else:
        candidates.extend([
            "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ])
    # Fallback search across common font paths
    search_dirs = [
        "/usr/share/fonts",
        "/usr/local/share/fonts",
        os.path.expanduser("~/.local/share/fonts"),
        "/System/Library/Fonts",
        "C:\\Windows\\Fonts",
    ]
    for d in search_dirs:
        if os.path.isdir(d):
            for root, _, files in os.walk(d):
                for fn in files:
                    low = fn.lower()
                    if "jetbrainsmono" in low or "dejavusansmono" in low:
                        slanted = "italic" in low or "oblique" in low
                        if not italic and slanted:
                            continue
                        if italic and ("italic" in low or "oblique" in low):
                            candidates.insert(0, os.path.join(root, fn))
                        elif bold and "bold" in low:
                            candidates.insert(0, os.path.join(root, fn))
                        elif not italic and not bold and ("regular" in low or "bold" not in low):
                            candidates.insert(0, os.path.join(root, fn))
                        else:
                            candidates.append(os.path.join(root, fn))
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def build_base_canvas() -> Image.Image:
    bg = hex_to_rgb(BG_HEX)
    grid = hex_to_rgb(GRID_HEX)

    # Vignette + base background via numpy
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    cx, cy = WIDTH * 0.5, HEIGHT * 0.48
    nx = (xx - cx) / (WIDTH * 0.62)
    ny = (yy - cy) / (HEIGHT * 0.62)
    dist2 = nx * nx + ny * ny
    vignette = np.clip(1.0 - 0.28 * dist2, 0.72, 1.0)

    arr = np.zeros((HEIGHT, WIDTH, 3), dtype=np.float32)
    arr[:, :, 0] = bg[0] * vignette
    arr[:, :, 1] = bg[1] * vignette
    arr[:, :, 2] = bg[2] * vignette

    img = Image.fromarray(arr.astype(np.uint8), mode="RGB")
    draw = ImageDraw.Draw(img)

    # Faint dot grid (24 px spacing)
    for y in range(GRID_SPACING // 2, HEIGHT - 36, GRID_SPACING):
        vy = 1.0 - 0.28 * (((y - cy) / (HEIGHT * 0.62)) ** 2)
        vy = max(0.72, min(1.0, vy))
        gc = (
            int(round(grid[0] * vy)),
            int(round(grid[1] * vy)),
            int(round(grid[2] * vy)),
        )
        for x in range(GRID_SPACING // 2, WIDTH, GRID_SPACING):
            draw.point((x, y), fill=gc)

    return img


def sample_polyline(pts: List[Tuple[float, float]], num_samples: int = 240) -> np.ndarray:
    seg_lens = []
    for i in range(len(pts) - 1):
        dx = pts[i + 1][0] - pts[i][0]
        dy = pts[i + 1][1] - pts[i][1]
        seg_lens.append(math.hypot(dx, dy))
    total = sum(seg_lens)
    if total == 0:
        return np.array([pts[0]] * num_samples, dtype=np.float32)

    cum = [0.0]
    for l in seg_lens:
        cum.append(cum[-1] + l)

    out = np.zeros((num_samples, 2), dtype=np.float32)
    seg_idx = 0
    for i in range(num_samples):
        s = (i / max(1, num_samples - 1)) * total
        while seg_idx < len(seg_lens) - 1 and cum[seg_idx + 1] < s:
            seg_idx += 1
        span = seg_lens[seg_idx]
        local_t = (s - cum[seg_idx]) / span if span > 1e-6 else 0.0
        x0, y0 = pts[seg_idx]
        x1, y1 = pts[seg_idx + 1]
        out[i, 0] = x0 + (x1 - x0) * local_t
        out[i, 1] = y0 + (y1 - y0) * local_t
    return out


def draw_arrowhead(
    draw: ImageDraw.ImageDraw,
    tip: Tuple[float, float],
    direction: Tuple[float, float],
    color: Tuple[int, int, int],
    size: float = 8.0,
) -> None:
    dx, dy = direction
    norm = math.hypot(dx, dy)
    if norm < 1e-6:
        return
    ux, uy = dx / norm, dy / norm
    px, py = -uy, ux
    bx = tip[0] - ux * size
    by = tip[1] - uy * size
    p1 = (tip[0], tip[1])
    p2 = (bx + px * (size * 0.55), by + py * (size * 0.55))
    p3 = (bx - px * (size * 0.55), by - py * (size * 0.55))
    draw.polygon([p1, p2, p3], fill=color)


def draw_dashed_polyline(
    draw: ImageDraw.ImageDraw,
    pts: List[Tuple[float, float]],
    color: Tuple[int, int, int],
    width: int,
    dash_len: float,
    gap_len: float,
    offset: float,
) -> None:
    period = dash_len + gap_len
    if period <= 1e-6:
        return
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-6:
            continue
        ux, uy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
        pos = -(offset % period)
        while pos < seg_len:
            s0 = max(0.0, pos)
            s1 = min(seg_len, pos + dash_len)
            if s1 > s0:
                draw.line(
                    [(x0 + ux * s0, y0 + uy * s0), (x0 + ux * s1, y0 + uy * s1)],
                    fill=color,
                    width=width,
                )
            pos += period


def draw_dotted_line(
    draw: ImageDraw.ImageDraw,
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    color: Tuple[int, int, int],
    dot_radius: float = 1.6,
    spacing: float = 8.0,
) -> None:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return
    ux, uy = dx / length, dy / length
    steps = int(length // spacing)
    for k in range(steps + 1):
        x = p0[0] + ux * (k * spacing)
        y = p0[1] + uy * (k * spacing)
        draw.ellipse(
            [x - dot_radius, y - dot_radius, x + dot_radius, y + dot_radius],
            fill=color,
        )


def draw_spaced_text(
    draw: ImageDraw.ImageDraw,
    pos: Tuple[float, float],
    text: str,
    font: ImageFont.ImageFont,
    fill: Tuple[int, int, int],
    tracking: float = 2.0,
    anchor: str = "center",
) -> None:
    if not text:
        return
    char_boxes = []
    total_w = 0.0
    max_h = 0.0
    for ch in text:
        bbox = draw.textbbox((0, 0), ch, font=font)
        cw = bbox[2] - bbox[0]
        ch_h = bbox[3] - bbox[1]
        char_boxes.append((ch, bbox, cw))
        total_w += cw + tracking
        if ch_h > max_h:
            max_h = ch_h
    total_w -= tracking

    x0, y0 = pos
    if anchor == "center":
        cur_x = x0 - total_w * 0.5
        cur_y = y0 - max_h * 0.5
    elif anchor == "left":
        cur_x = x0
        cur_y = y0 - max_h * 0.5
    else:
        cur_x = x0 - total_w * 0.5
        cur_y = y0 - max_h * 0.5

    for ch, bbox, cw in char_boxes:
        draw.text((cur_x - bbox[0], cur_y - bbox[1]), ch, font=font, fill=fill)
        cur_x += cw + tracking


def render_frame(
    t: float,
    base_img: Image.Image,
    fonts: Dict[str, ImageFont.ImageFont],
) -> Image.Image:
    # Periodic 10s cycle helper so t=0 and t=DURATION are identical
    phase = (t % DURATION) / DURATION
    two_pi_phase = phase * 2.0 * math.pi

    frame = base_img.copy()
    draw = ImageDraw.Draw(frame, "RGBA")
    glow_layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_layer, "RGBA")

    c_bg = hex_to_rgb(BG_HEX)
    c_fill = hex_to_rgb(NODE_FILL_HEX)
    c_stroke = hex_to_rgb(NODE_STROKE_HEX)
    c_title_idle = hex_to_rgb(TITLE_IDLE_HEX)
    c_sub_idle = hex_to_rgb(SUBTITLE_IDLE_HEX)
    c_label = hex_to_rgb(LABEL_HEX)
    c_cyan = hex_to_rgb(CYAN_HEX)
    c_violet = hex_to_rgb(VIOLET_HEX)
    c_amber = hex_to_rgb(AMBER_HEX)
    c_green = hex_to_rgb(NEON_GREEN_HEX)
    c_white = hex_to_rgb(WHITE_HEX)

    # --- Node Geometry (matches reference layout) ---
    # Row 1: y = 115, height = 74
    r1_y = 115
    r1_h = 74
    nodes = {
        "python": {
            "kind": "oval",
            "box": (36, r1_y, 246, r1_y + r1_h),
            "title": "Python code",
            "subtitle": "entry point + inputs",
        },
        "triage": {
            "kind": "rect",
            "box": (316, r1_y, 540, r1_y + r1_h),
            "title": "Triage",
            "subtitle": "triage.py · profile first",
        },
        "golden": {
            "kind": "rect",
            "box": (616, r1_y, 840, r1_y + r1_h),
            "title": "Golden master",
            "subtitle": "scaffold_harness.py · mocks",
        },
        "autofix": {
            "kind": "rect",
            "box": (916, r1_y, 1140, r1_y + r1_h),
            "title": "Fix and transform",
            "subtitle": "autofix.py · small batches",
        },
        "validate": {
            "kind": "diamond",
            "cx": 1028,
            "cy": 385,
            "rx": 108,
            "ry": 74,
            "title": "validate.py",
            "subtitle": "PASS?",
        },
        "revert": {
            "kind": "rect",
            "box": (916, 535, 1140, 609),
            "title": "Revert the change",
            "subtitle": "any verdict but PASS",
        },
        "harness": {
            "kind": "rect",
            "box": (616, 348, 840, 422),
            "title": "Harness strength",
            "subtitle": "mutants.py · diffcheck.py",
        },
        "report": {
            "kind": "oval",
            "box": (316, 348, 540, 422),
            "title": "Report and deliver",
            "subtitle": "bench · make_report.py",
        },
    }

    # --- Edge Polylines ---
    edges = {
        "e_py_tri": {
            "pts": [(246, 152), (316, 152)],
            "arrow_dir": (1, 0),
            "label": None,
            "label_pos": None,
        },
        "e_tri_gold": {
            "pts": [(540, 152), (616, 152)],
            "arrow_dir": (1, 0),
            "label": "MODE",
            "label_pos": (578, 134),
        },
        "e_gold_fix": {
            "pts": [(840, 152), (916, 152)],
            "arrow_dir": (1, 0),
            "label": "HARNESS",
            "label_pos": (878, 134),
        },
        "e_fix_val": {
            "pts": [(1028, 189), (1028, 311)],
            "arrow_dir": (0, 1),
            "label": "EACH BATCH",
            "label_pos": (1082, 250),
        },
        "e_val_rev": {
            "pts": [(1028, 459), (1028, 535)],
            "arrow_dir": (0, 1),
            "label": "NOT PASS",
            "label_pos": (1072, 497),
        },
        "e_rev_retry": {
            "pts": [(1140, 572), (1176, 572), (1176, 152), (1140, 152)],
            "arrow_dir": (-1, 0),
            "label": "RETRY",
            "label_pos": (1148, 462),
            "dashed": True,
        },
        "e_val_har": {
            "pts": [(920, 385), (840, 385)],
            "arrow_dir": (-1, 0),
            "label": "PASS",
            "label_pos": (880, 367),
        },
        "e_har_rep": {
            "pts": [(616, 385), (540, 385)],
            "arrow_dir": (-1, 0),
            "label": "BENCH",
            "label_pos": (578, 367),
        },
    }

    # --- Choreography State for time t in [0, 10) ---
    # Ease-out envelope near t=0 and t=10 so t=0 and t=10 match idle state
    loop_env = math.sin(phase * math.pi) ** 0.35 if 0 < phase < 1 else 0.0

    # Node activation intensities [0..1] and retype progress [0..1]
    node_active: Dict[str, float] = {k: 0.0 for k in nodes}
    node_type_prog: Dict[str, float] = {k: 1.0 for k in nodes}
    node_color_override: Dict[str, Tuple[int, int, int]] = {}
    node_scanline: Dict[str, Optional[float]] = {k: None for k in nodes}

    def set_node_window(
        name: str,
        t_start: float,
        t_peak: float,
        t_end: float,
        color: Tuple[int, int, int] = c_cyan,
    ) -> None:
        if t_start <= t <= t_peak:
            u = ease_io((t - t_start) / max(1e-6, t_peak - t_start))
            node_active[name] = max(node_active[name], u)
            node_type_prog[name] = min(1.0, u * 1.15)
            if u > 0.15:
                node_color_override[name] = color
        elif t_peak < t <= t_end:
            u = 1.0 - ease_io((t - t_peak) / max(1e-6, t_end - t_peak))
            node_active[name] = max(node_active[name], u)
            if u > 0.15:
                node_color_override[name] = color

    # 0.0 - 1.0s: Python code -> Triage
    set_node_window("python", 0.04, 0.25, 1.0, c_cyan)
    set_node_window("triage", 0.75, 1.05, 1.55, c_cyan)

    # 1.0 - 2.0s: Triage -> Golden master
    set_node_window("golden", 1.75, 2.05, 2.55, c_cyan)

    # 2.0 - 3.0s: Golden master -> Fix and transform
    set_node_window("autofix", 2.75, 3.05, 3.55, c_cyan)

    # 3.0 - 4.0s: down to validate.py; diamond pulses violet twice ("evaluating")
    set_node_window("validate", 3.65, 3.95, 4.35, c_violet)

    # 4.0 - 5.0s: FAIL branch -> Revert the change (amber)
    set_node_window("revert", 4.65, 4.95, 5.45, c_amber)

    # 5.0 - 6.0s: RETRY loop back into Fix and transform
    set_node_window("autofix", 5.75, 6.05, 6.45, c_cyan)

    # 6.0 - 7.0s: second pass down to validate.py; flashes green
    set_node_window("validate", 6.65, 6.95, 7.35, c_green)

    # 7.0 - 8.0s: PASS branch -> Harness strength (neon green) + brief scanline sweep
    set_node_window("harness", 7.65, 7.95, 8.45, c_green)
    if 7.65 <= t <= 8.35:
        node_scanline["harness"] = (t - 7.65) / 0.70

    # 8.0 - 9.0s: Harness strength -> Report and deliver (cyan), soft green glow + badge
    set_node_window("report", 8.65, 8.95, 9.35, c_cyan)

    # 9.0 - 10.0s: ease everything back to idle matching frame 0
    if t > 9.0:
        fade_out = 1.0 - ease_io((t - 9.0) / 1.0)
        for k in node_active:
            node_active[k] *= fade_out

    # Diamond pulse state (violet twice during 3.1-4.0s, green during 6.7-7.2s)
    diamond_glow_color = c_violet
    diamond_pulse = 0.0
    if 3.1 <= t <= 4.05:
        p = (t - 3.1) / 0.95
        # Two smooth pulses
        pulse1 = math.sin(min(1.0, p / 0.5) * math.pi) if p <= 0.5 else 0.0
        pulse2 = math.sin(min(1.0, max(0.0, (p - 0.5) / 0.5)) * math.pi) if p > 0.5 else 0.0
        diamond_pulse = max(pulse1, pulse2)
        diamond_glow_color = c_violet
    elif 6.7 <= t <= 7.35:
        p = (t - 6.7) / 0.65
        diamond_pulse = math.sin(p * math.pi)
        diamond_glow_color = c_green

    # --- Active Packet Definition ---
    # Each entry: (edge_id, start_t, end_t, color)
    packet_segments = [
        ("e_py_tri", 0.05, 0.95, c_cyan),
        ("e_tri_gold", 1.05, 1.95, c_cyan),
        ("e_gold_fix", 2.05, 2.95, c_cyan),
        ("e_fix_val", 3.05, 3.85, c_cyan),
        ("e_val_rev", 4.05, 4.90, c_amber),
        ("e_rev_retry", 5.05, 5.95, c_amber),
        ("e_fix_val", 6.05, 6.85, c_cyan),
        ("e_val_har", 7.05, 7.90, c_green),
        ("e_har_rep", 8.05, 8.95, c_cyan),
    ]

    active_packet: Optional[Tuple[str, float, Tuple[int, int, int]]] = None
    for eid, t0, t1, pcol in packet_segments:
        if t0 <= t <= t1:
            prog = ease_io((t - t0) / (t1 - t0))
            active_packet = (eid, prog, pcol)
            break

    # --- Draw Edges (Idle + Shimmer + Active Highlights) ---
    shimmer_pos = phase  # [0, 1) periodic shimmer along edges
    retry_dash_offset = phase * 160.0  # marching dashes over full 10s loop

    for eid, ed in edges.items():
        pts = ed["pts"]
        is_dashed = ed.get("dashed", False)
        base_col = c_amber if is_dashed else c_stroke

        if is_dashed:
            draw_dashed_polyline(
                draw,
                pts,
                lerp_color(c_stroke, c_amber, 0.55 + 0.25 * math.sin(two_pi_phase)),
                width=2,
                dash_len=9.0,
                gap_len=7.0,
                offset=retry_dash_offset,
            )
        else:
            draw.line(pts, fill=base_col, width=2)

        # Subtle idle current shimmer
        sampled = sample_polyline(pts, num_samples=80)
        sh_idx = int(shimmer_pos * (len(sampled) - 1))
        for k in range(-4, 5):
            idx = sh_idx + k
            if 0 <= idx < len(sampled):
                w = (1.0 - abs(k) / 5.0) * 0.35 * loop_env
                if w > 0.02:
                    sc = lerp_color(base_col, c_cyan, w)
                    x0, y0 = sampled[idx]
                    draw.ellipse([x0 - 1.5, y0 - 1.5, x0 + 1.5, y0 + 1.5], fill=sc)

        # Highlight edge if packet is currently traveling it
        arrow_col = c_amber if is_dashed else c_stroke
        if active_packet and active_packet[0] == eid:
            _, prog, pcol = active_packet
            end_i = max(1, int(prog * (len(sampled) - 1)))
            trail_pts = [(float(sampled[i, 0]), float(sampled[i, 1])) for i in range(end_i + 1)]
            if len(trail_pts) >= 2:
                if is_dashed:
                    draw_dashed_polyline(
                        draw,
                        trail_pts,
                        pcol,
                        width=3,
                        dash_len=9.0,
                        gap_len=7.0,
                        offset=retry_dash_offset,
                    )
                else:
                    draw.line(trail_pts, fill=pcol, width=3)
            arrow_col = pcol
        elif eid == "e_val_har" and t > 7.85:
            # Verified path stays subtly lit after pass until ease-out
            keep = 1.0 - ease_io((t - 9.0) / 1.0) if t > 9.0 else 1.0
            if keep > 0.05:
                arrow_col = lerp_color(c_stroke, c_green, keep)
                draw.line(pts, fill=arrow_col, width=2)

        draw_arrowhead(draw, pts[-1], ed["arrow_dir"], arrow_col, size=8.5)

        # Edge label
        if ed["label"] and ed["label_pos"]:
            lbl_col = c_label
            if eid == "e_val_har" and 7.05 <= t <= 9.2:
                lbl_col = lerp_color(c_label, c_green, 0.85)
            elif eid == "e_val_rev" and 4.05 <= t <= 5.3:
                lbl_col = lerp_color(c_label, c_amber, 0.85)
            elif eid == "e_rev_retry" and 5.05 <= t <= 6.0:
                lbl_col = lerp_color(c_label, c_amber, 0.9)
            draw_spaced_text(
                draw,
                ed["label_pos"],
                ed["label"],
                fonts["label"],
                lbl_col,
                tracking=1.8,
                anchor="center",
            )

    # --- Tagline + Dotted Leader Line to Revert ---
    tagline_str = "if it isn't proven equivalent, it doesn't ship"
    tagline_pos = (36, 646)
    revert_flash = 0.0
    if 4.65 <= t <= 5.55:
        revert_flash = math.sin(((t - 4.65) / 0.90) * math.pi)
    tag_col = lerp_color(c_sub_idle, c_amber, 0.85 * revert_flash)
    draw.text(tagline_pos, tagline_str, font=fonts["tagline"], fill=tag_col)

    leader_start = (500, 654)
    leader_end = (908, 572)
    draw_dotted_line(draw, leader_start, leader_end, lerp_color(c_stroke, c_amber, 0.65 * revert_flash), dot_radius=1.6, spacing=9.0)
    draw.ellipse(
        [leader_end[0] - 3.5, leader_end[1] - 3.5, leader_end[0] + 3.5, leader_end[1] + 3.5],
        fill=lerp_color(c_stroke, c_amber, 0.75 * revert_flash),
    )

    # --- Draw Nodes ---
    for name, nd in nodes.items():
        act = node_active[name]
        accent = node_color_override.get(name, c_cyan)
        stroke_col = lerp_color(c_stroke, accent, act)
        fill_col = c_fill

        # Report oval soft green glow during 8.65 - 9.6s
        report_green = 0.0
        if name == "report" and 8.65 <= t <= 9.65:
            report_green = math.sin(((t - 8.65) / 1.0) * math.pi)
            fill_col = lerp_color(c_fill, (12, 34, 24), 0.75 * report_green)
            stroke_col = lerp_color(stroke_col, c_green, 0.75 * report_green)

        if nd["kind"] in ("oval", "rect"):
            x0, y0, x1, y1 = nd["box"]
            radius = (y1 - y0) * 0.5 if nd["kind"] == "oval" else 10.0

            draw.rounded_rectangle(
                [x0, y0, x1, y1],
                radius=radius,
                fill=fill_col,
                outline=stroke_col,
                width=2,
            )

            # Outer glow on stroke layer
            if act > 0.05 or report_green > 0.05:
                g_col = c_green if report_green > act else accent
                g_amp = max(act, report_green)
                alpha = int(min(220, g_amp * 185))
                gdraw.rounded_rectangle(
                    [x0, y0, x1, y1],
                    radius=radius,
                    outline=(g_col[0], g_col[1], g_col[2], alpha),
                    width=5,
                )

            # Brief scanline sweep on Harness strength
            scan_p = node_scanline.get(name)
            if scan_p is not None:
                sy = y0 + scan_p * (y1 - y0)
                draw.line([(x0 + 4, sy), (x1 - 4, sy)], fill=c_green, width=2)

            # Title & retyping subtitle
            cx_n = (x0 + x1) * 0.5
            t_bbox = draw.textbbox((0, 0), nd["title"], font=fonts["title"])
            tw, th = t_bbox[2] - t_bbox[0], t_bbox[3] - t_bbox[1]
            title_col = lerp_color(c_title_idle, c_white, act)
            draw.text((cx_n - tw * 0.5, y0 + 14 - t_bbox[1]), nd["title"], font=fonts["title"], fill=title_col)

            full_sub = nd["subtitle"]
            prog = node_type_prog[name]
            n_chars = int(round(prog * len(full_sub)))
            shown_sub = full_sub[:n_chars]
            sub_col = lerp_color(c_sub_idle, c_title_idle, min(1.0, act * 0.8 + 0.2))
            s_bbox = draw.textbbox((0, 0), shown_sub, font=fonts["subtitle"])
            sw = s_bbox[2] - s_bbox[0]
            sub_y = y0 + 44 - s_bbox[1]
            draw.text((cx_n - sw * 0.5, sub_y), shown_sub, font=fonts["subtitle"], fill=sub_col)

            # Blinking block cursor while typing
            if 0.0 < prog < 1.0 and act > 0.15:
                blink = int((t * 8.0) % 2) == 0
                if blink:
                    cur_x = cx_n + sw * 0.5 + 2
                    draw.rectangle(
                        [cur_x, sub_y, cur_x + 7, sub_y + 13],
                        fill=accent,
                    )

            # Small "✓ EQUIVALENT" badge fading in above Report oval
            if name == "report" and 8.75 <= t <= 9.65:
                badge_alpha = math.sin(((t - 8.75) / 0.90) * math.pi)
                if badge_alpha > 0.05:
                    badge_txt = "✓ EQUIVALENT"
                    b_bbox = draw.textbbox((0, 0), badge_txt, font=fonts["badge"])
                    bw, bh = b_bbox[2] - b_bbox[0], b_bbox[3] - b_bbox[1]
                    bx0 = cx_n - bw * 0.5 - 8
                    by0 = y0 - 28
                    bx1 = cx_n + bw * 0.5 + 8
                    by1 = by0 + bh + 8
                    b_bg = lerp_color(c_bg, (16, 48, 32), badge_alpha)
                    b_fg = lerp_color(c_bg, c_green, badge_alpha)
                    draw.rounded_rectangle([bx0, by0, bx1, by1], radius=5, fill=b_bg, outline=b_fg, width=1)
                    draw.text((bx0 + 8 - b_bbox[0], by0 + 4 - b_bbox[1]), badge_txt, font=fonts["badge"], fill=b_fg)

        elif nd["kind"] == "diamond":
            cx_d, cy_d, rx_d, ry_d = nd["cx"], nd["cy"], nd["rx"], nd["ry"]
            poly = [
                (cx_d, cy_d - ry_d),
                (cx_d + rx_d, cy_d),
                (cx_d, cy_d + ry_d),
                (cx_d - rx_d, cy_d),
            ]
            d_stroke = lerp_color(c_violet, diamond_glow_color, max(act, diamond_pulse))
            draw.polygon(poly, fill=c_fill, outline=d_stroke)
            draw.line(poly + [poly[0]], fill=d_stroke, width=2)

            glow_amp = max(act * 0.6, diamond_pulse)
            if glow_amp > 0.05:
                g_alpha = int(min(220, glow_amp * 195))
                gdraw.line(
                    poly + [poly[0]],
                    fill=(diamond_glow_color[0], diamond_glow_color[1], diamond_glow_color[2], g_alpha),
                    width=6,
                )

            t_bbox = draw.textbbox((0, 0), nd["title"], font=fonts["title"])
            tw = t_bbox[2] - t_bbox[0]
            draw.text(
                (cx_d - tw * 0.5, cy_d - 22 - t_bbox[1]),
                nd["title"],
                font=fonts["title"],
                fill=lerp_color(c_title_idle, c_white, max(act, diamond_pulse)),
            )

            s_bbox = draw.textbbox((0, 0), nd["subtitle"], font=fonts["subtitle"])
            sw = s_bbox[2] - s_bbox[0]
            draw.text(
                (cx_d - sw * 0.5, cy_d + 6 - s_bbox[1]),
                nd["subtitle"],
                font=fonts["subtitle"],
                fill=lerp_color(c_sub_idle, diamond_glow_color, max(act, diamond_pulse) * 0.8),
            )

    # Composite blurred glow layer
    blurred_glow = glow_layer.filter(ImageFilter.GaussianBlur(radius=7))
    frame = Image.alpha_composite(frame.convert("RGBA"), blurred_glow).convert("RGB")
    draw = ImageDraw.Draw(frame)

    # --- Glowing Data Packet (8 px dot + short fading comet trail) ---
    if active_packet is not None:
        eid, prog, pcol = active_packet
        sampled = sample_polyline(edges[eid]["pts"], num_samples=160)
        idx = min(len(sampled) - 1, int(prog * (len(sampled) - 1)))
        px, py = float(sampled[idx, 0]), float(sampled[idx, 1])

        # Short fading comet trail
        trail_steps = 14
        for k in range(trail_steps, 0, -1):
            t_idx = max(0, idx - k)
            tx, ty = float(sampled[t_idx, 0]), float(sampled[t_idx, 1])
            fade = ((trail_steps - k) / trail_steps) ** 1.6
            r = max(1.5, 4.0 * fade)
            tc = lerp_color(c_bg, pcol, fade * 0.85)
            draw.ellipse([tx - r, ty - r, tx + r, ty + r], fill=tc)

        # 8 px diameter dot (radius 4 px) + bright core
        draw.ellipse([px - 6, py - 6, px + 6, py + 6], fill=lerp_color(c_bg, pcol, 0.35))
        draw.ellipse([px - 4, py - 4, px + 4, py + 4], fill=pcol)
        draw.ellipse([px - 2, py - 2, px + 2, py + 2], fill=c_white)

    # --- Legend Row (Bottom Strip) ---
    leg_y = 690
    draw.line([(60, leg_y - 14), (WIDTH - 60, leg_y - 14)], fill=c_stroke, width=1)

    x_cursor = 60.0
    # 1. Oval = Start / end
    draw.rounded_rectangle([x_cursor, leg_y - 7, x_cursor + 28, leg_y + 7], radius=7, fill=c_fill, outline=c_stroke, width=1)
    draw.text((x_cursor + 36, leg_y - 7), "Start / end", font=fonts["legend"], fill=c_sub_idle)
    x_cursor += 155

    # 2. Rectangle = Step
    draw.rounded_rectangle([x_cursor, leg_y - 7, x_cursor + 24, leg_y + 7], radius=3, fill=c_fill, outline=c_stroke, width=1)
    draw.text((x_cursor + 32, leg_y - 7), "Step", font=fonts["legend"], fill=c_sub_idle)
    x_cursor += 105

    # 3. Diamond = Gate
    dx_c = x_cursor + 12
    draw.polygon([(dx_c, leg_y - 8), (dx_c + 12, leg_y), (dx_c, leg_y + 8), (dx_c - 12, leg_y)], fill=c_fill, outline=c_violet)
    draw.text((x_cursor + 32, leg_y - 7), "Gate", font=fonts["legend"], fill=c_sub_idle)
    x_cursor += 105

    # 4. Green arrow = Verified path
    draw.line([(x_cursor, leg_y), (x_cursor + 24, leg_y)], fill=c_green, width=2)
    draw_arrowhead(draw, (x_cursor + 28, leg_y), (1, 0), c_green, size=6)
    draw.text((x_cursor + 36, leg_y - 7), "Verified path", font=fonts["legend"], fill=c_sub_idle)
    x_cursor += 165

    # 5. Amber dashed arrow = Retry loop
    draw_dashed_polyline(draw, [(x_cursor, leg_y), (x_cursor + 22, leg_y)], c_amber, width=2, dash_len=5, gap_len=4, offset=0)
    draw_arrowhead(draw, (x_cursor + 27, leg_y), (1, 0), c_amber, size=6)
    draw.text((x_cursor + 35, leg_y - 7), "Retry loop", font=fonts["legend"], fill=c_sub_idle)

    # --- Subtle CRT Scanline Overlay (2 px lines at 4% opacity, drifting slowly downward) ---
    # Drift by an integer multiple of 2 px over the full 10s cycle so frame 0 == frame N
    drift_px = int(round(phase * 24)) * 2
    scan_arr = np.array(frame, dtype=np.float32)
    y_idx = np.arange(HEIGHT)
    line_mask = (((y_idx - drift_px) % 4) < 2)[:, None, None]
    scan_arr = np.where(line_mask, scan_arr * 0.96, scan_arr)

    return Image.fromarray(np.clip(scan_arr, 0, 255).astype(np.uint8), mode="RGB")


def main() -> None:
    fonts = {
        "title": load_mono_font(TITLE_FONT_SIZE, bold=True),
        "subtitle": load_mono_font(SUBTITLE_FONT_SIZE),
        "label": load_mono_font(LABEL_FONT_SIZE, bold=True),
        "tagline": load_mono_font(TAGLINE_FONT_SIZE, italic=True),
        "badge": load_mono_font(BADGE_FONT_SIZE, bold=True),
        "legend": load_mono_font(LEGEND_FONT_SIZE),
    }

    base_img = build_base_canvas()
    total_frames = int(round(FPS * DURATION))
    frame_duration_ms = int(round(1000.0 / FPS))

    raw_frames: List[Image.Image] = []
    for idx in range(total_frames):
        t = (idx / total_frames) * DURATION
        raw_frames.append(render_frame(t, base_img, fonts))

    # Build a shared palette from composite reference frames so colors stay consistent
    # and LZW compression remains compact under 6 MB.
    sample_indices = sorted(set(int(i * (total_frames - 1) / 11) for i in range(12)))
    sample_montage = Image.new("RGB", (WIDTH * 3, HEIGHT * 4))
    for m_i, f_i in enumerate(sample_indices):
        gx = (m_i % 3) * WIDTH
        gy = (m_i // 3) * HEIGHT
        sample_montage.paste(raw_frames[f_i], (gx, gy))

    for colors in (160, 128, 96):
        palette_img = sample_montage.quantize(
            colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE
        )
        quantized_frames = [
            f.quantize(palette=palette_img, dither=Image.Dither.NONE) for f in raw_frames
        ]
        quantized_frames[0].save(
            OUTPUT_PATH,
            save_all=True,
            append_images=quantized_frames[1:],
            duration=frame_duration_ms,
            loop=0,
            optimize=True,
        )
        if os.path.getsize(OUTPUT_PATH) < MAX_FILE_BYTES:
            break


if __name__ == "__main__":
    main()