"""
modules/motion_graphics.py
Программный генератор моушн-графики (16:9 HD/FullHD) в стиле документалок ЭкзоМир / Netflix / Lemmino.
Парсит теги [МОУШН-ГРАФИКА: ...] прямо из сценария и рендерит плавные MP4-сцены:
- TIMELINE: анимированный таймлайн эпох/дат с бегущим счётчиком и выноской
- SCALE: инфографика сравнения размеров/величин (анимированные шкалы)
- KPI: ударный радар / карточки ключевых цифр и фактов
"""

import math
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _ease_in_out(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 3.0 * x * x - 2.0 * x * x * x


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    sans = (
        ["C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/calibrib.ttf", "C:/Windows/Fonts/arialbd.ttf"]
        if bold
        else ["C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/calibri.ttf", "C:/Windows/Fonts/arial.ttf"]
    )
    for fp in sans:
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def _parse_kv_params(raw_body: str) -> Dict[str, str]:
    """Извлекает пары Ключ="Значение" или Ключ=Значение из строки тега."""
    params: Dict[str, str] = {}
    for m in re.finditer(r'([A-Za-zА-Яа-яЁё0-9_]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^|\]]+))', raw_body):
        k = m.group(1).strip().lower()
        v = (m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))).strip()
        params[k] = v
    return params


def extract_motion_cues_with_positions(script_text: str) -> List[Dict[str, Any]]:
    """
    Находит все теги [МОУШН-ГРАФИКА: ...] в сценарии, определяет их относительную позицию (0.0..1.0)
    в чистом тексте озвучки и возвращает структурированные описания сцен.
    """
    if not script_text:
        return []

    # Если есть раздел "### ЧИСТЫЙ ТЕКСТ ДЛЯ ОЗВУЧКИ:", приоритетно ищем там, иначе по всему тексту
    m_clean = re.search(r"###\s*ЧИСТЫЙ ТЕКСТ ДЛЯ ОЗВУЧКИ:\s*(.*)", script_text, flags=re.DOTALL | re.IGNORECASE)
    target_text = m_clean.group(1) if m_clean and "[МОУШН-ГРАФИКА" in m_clean.group(1).upper() else script_text

    tag_pat = re.compile(r"\[МОУШН-ГРАФИКА:\s*([^\]]+)\]", flags=re.IGNORECASE)
    matches = list(tag_pat.finditer(target_text))
    if not matches:
        return []

    total_len = max(1, len(target_text))
    cues: List[Dict[str, Any]] = []
    for m in matches:
        body = m.group(1).strip()
        head = body.split("|", 1)[0].strip().upper()
        cue_type = "KPI"
        if "TIMELINE" in head or "ТАЙМЛАЙН" in head:
            cue_type = "TIMELINE"
        elif "SCALE" in head or "МАСШТАБ" in head or "СРАВНЕН" in head:
            cue_type = "SCALE"

        params = _parse_kv_params(body)
        cues.append({
            "type": cue_type,
            "raw": m.group(0),
            "pos_ratio": m.start() / total_len,
            "params": params,
        })
    return cues


class MotionGraphicsRenderer:
    """Рендерит сцены моушн-графики в MP4 (16:9) через PIL + NumPy + FFmpeg."""

    def __init__(self, resolution: Tuple[int, int] = (1280, 720), fps: int = 30):
        self.w, self.h = resolution
        self.fps = fps
        self.ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        self.scale = self.w / 1920.0

        self.f_title = _load_font(max(24, int(56 * self.scale)), True)
        self.f_big = _load_font(max(32, int(92 * self.scale)), True)
        self.f_med = _load_font(max(18, int(36 * self.scale)), True)
        self.f_sm = _load_font(max(14, int(25 * self.scale)), False)
        self.f_tag = _load_font(max(14, int(23 * self.scale)), True)

        self._bg_base = self._build_bg_base()
        rng = np.random.default_rng(42)
        self._stars = [
            (
                rng.uniform(0, self.w),
                rng.uniform(0, self.h),
                max(1.0, rng.uniform(1.1, 2.8) * self.scale),
                rng.uniform(10, 32) * self.scale,
                int(rng.integers(90, 205)),
            )
            for _ in range(60)
        ]

    def _s(self, v: float) -> int:
        return int(round(v * self.scale))

    def _build_bg_base(self) -> Image.Image:
        im = Image.new("RGBA", (self.w, self.h), (8, 11, 18, 255))
        d = ImageDraw.Draw(im)
        step = max(32, self._s(80))
        for gx in range(0, self.w, step):
            d.line([(gx, 0), (gx, self.h)], fill=(25, 36, 54, 70), width=1)
        for gy in range(0, self.h, step):
            d.line([(0, gy), (self.w, gy)], fill=(25, 36, 54, 70), width=1)

        ys, xs = np.mgrid[0:self.h, 0:self.w]
        dist = np.sqrt(((xs - self.w * 0.5) / (self.w * 0.55)) ** 2 + ((ys - self.h * 0.48) / (self.h * 0.55)) ** 2)
        glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2.0
        rgba = np.zeros((self.h, self.w, 4), dtype=np.uint8)
        rgba[..., 0] = 20
        rgba[..., 1] = 65
        rgba[..., 2] = 115
        rgba[..., 3] = (glow * 95).astype(np.uint8)
        return Image.alpha_composite(im, Image.fromarray(rgba))

    def _draw_bg(self, t: float) -> Image.Image:
        im = self._bg_base.copy()
        d = ImageDraw.Draw(im)
        for sx, sy, sr, spd, sa in self._stars:
            x = (sx - t * spd) % self.w
            y = (sy + math.sin(t * 0.8 + sx) * 5 * self.scale) % self.h
            d.ellipse([x - sr, y - sr, x + sr, y + sr], fill=(175, 215, 255, sa))

        col_hud = (70, 150, 220, 130)
        m = self._s(44)
        ln = self._s(36)
        w_line = max(2, self._s(3))
        for cx, cy, dx, dy in [(m, m, 1, 1), (self.w - m, m, -1, 1), (m, self.h - m, 1, -1), (self.w - m, self.h - m, -1, -1)]:
            d.line([(cx, cy), (cx + dx * ln, cy)], fill=col_hud, width=w_line)
            d.line([(cx, cy), (cx, cy + dy * ln)], fill=col_hud, width=w_line)
        return im

    @staticmethod
    def _parse_float(val: str, default: float) -> float:
        m = re.search(r"-?\d+(?:[.,]\d+)?", str(val or ""))
        if not m:
            return default
        try:
            return float(m.group(0).replace(",", "."))
        except Exception:
            return default

    def _draw_timeline(self, im: Image.Image, lt: float, dur: float, params: Dict[str, str]) -> None:
        d = ImageDraw.Draw(im)
        title = (params.get("заголовок") or params.get("title") or "ХРОНОЛОГИЯ ЭПОХ").upper()[:46]
        unit = (params.get("единица") or params.get("unit") or "МЛН ЛЕТ НАЗАД").upper()[:24]
        v_from = self._parse_float(params.get("от") or params.get("from") or "252", 252.0)
        v_to = self._parse_float(params.get("до") or params.get("to") or "66", 66.0)
        card = (params.get("карточка") or params.get("card") or "КЛЮЧЕВОЙ ПОВОРОТ ИСТОРИИ").upper()[:54]

        p_t = _ease_out_cubic(lt / 0.7)
        y_off = int((1.0 - p_t) * self._s(30))
        a_t = int(p_t * 255)

        d.text((self._s(120), self._s(105) + y_off), "ХРОНОЛОГИЯ • ТАЙМЛАЙН", font=self.f_tag, fill=(90, 200, 255, a_t))
        d.text((self._s(120), self._s(145) + y_off), title, font=self.f_title, fill=(245, 248, 255, a_t))
        d.rectangle([self._s(120), self._s(225), self._s(120) + int(self._s(340) * p_t), self._s(231)], fill=(255, 185, 65, 240))

        p_cnt = _ease_in_out((lt - 0.25) / max(1.5, dur * 0.55))
        cur_v = v_from + (v_to - v_from) * p_cnt
        num_str = f"{cur_v:.1f}" if (abs(v_from) < 1000 and ("." in str(params.get("до", "")) or cur_v < 300)) else f"{cur_v:.0f}"
        d.text((self._s(120), self._s(315)), f"{num_str} {unit}", font=self.f_big, fill=(255, 200, 78, 255))

        x0, x1, ty = self._s(140), self.w - self._s(140), self._s(640)
        d.line([(x0, ty), (x1, ty)], fill=(60, 80, 110, 180), width=max(3, self._s(6)))
        px = int(x0 + (x1 - x0) * p_cnt)
        d.line([(x0, ty), (px, ty)], fill=(255, 185, 65, 255), width=max(4, self._s(8)))

        mid_v = (v_from + v_to) / 2.0
        for frac, lbl in [(0.0, f"{v_from:.0f}"), (0.5, f"{mid_v:.0f}"), (0.92, f"{v_to:.0f}")]:
            mx = int(x0 + (x1 - x0) * frac)
            active = p_cnt >= frac
            col = (255, 195, 70, 255) if active else (95, 115, 145, 200)
            r = max(6, self._s(11))
            d.ellipse([mx - r, ty - r, mx + r, ty + r], fill=(12, 16, 24, 255), outline=col, width=max(2, self._s(4)))
            d.text((mx - self._s(35), ty - self._s(58)), lbl, font=self.f_med, fill=col)

        pulse = self._s(13 + 5 * math.sin(lt * 8.0))
        d.ellipse([px - pulse, ty - pulse, px + pulse, ty + pulse], outline=(255, 195, 70, 130), width=max(2, self._s(3)))
        r_dot = max(5, self._s(10))
        d.ellipse([px - r_dot, ty - r_dot, px + r_dot, ty + r_dot], fill=(255, 220, 110, 255))

        if lt > dur * 0.35:
            p_c = _ease_out_cubic((lt - dur * 0.35) / 0.6)
            cy = int(self._s(780) + (1.0 - p_c) * self._s(25))
            ca = int(p_c * 235)
            d.rounded_rectangle([self._s(120), cy, self.w - self._s(180), cy + self._s(110)], radius=max(8, self._s(14)), fill=(18, 26, 42, ca), outline=(255, 185, 65, ca), width=2)
            d.text((self._s(155), cy + self._s(32)), card, font=self.f_med, fill=(255, 205, 90, ca))

    def _draw_scale(self, im: Image.Image, lt: float, dur: float, params: Dict[str, str]) -> None:
        d = ImageDraw.Draw(im)
        title = (params.get("заголовок") or params.get("title") or "СРАВНЕНИЕ МАСШТАБОВ").upper()[:46]
        unit = params.get("единица") or params.get("unit") or "м"
        raw_data = params.get("данные") or params.get("data") or "Объект A=12.0; Объект B=6.5; Человек=1.7"

        items: List[Tuple[str, float]] = []
        for part in re.split(r"[;,]", raw_data):
            if "=" in part:
                lbl, val_s = part.split("=", 1)
                items.append((lbl.strip().upper()[:28], self._parse_float(val_s, 1.0)))
        if not items:
            items = [("ОБЪЕКТ 1", 10.0), ("ОБЪЕКТ 2", 4.5), ("ЧЕЛОВЕК", 1.7)]
        items = items[:4]
        max_v = max(v for _, v in items) * 1.12 or 1.0

        p_t = _ease_out_cubic(lt / 0.7)
        d.text((self._s(120), self._s(105)), "ИНФОГРАФИКА • МАСШТАБ", font=self.f_tag, fill=(80, 235, 190, int(255 * p_t)))
        d.text((self._s(120), self._s(145)), title, font=self.f_title, fill=(245, 248, 255, int(255 * p_t)))
        d.rectangle([self._s(120), self._s(225), self._s(120) + int(self._s(360) * p_t), self._s(231)], fill=(80, 235, 190, 240))

        palette = [(255, 185, 65, 255), (70, 225, 185, 255), (110, 175, 255, 255), (185, 155, 255, 255)]
        max_bar_w = self._s(1180)
        y_start = self._s(315)
        step_y = self._s(155)
        for idx, (lbl, val) in enumerate(items):
            by = y_start + idx * step_y
            p_b = _ease_out_cubic((lt - 0.2 - idx * 0.22) / 0.95)
            cur_val = val * p_b
            cur_w = int(max_bar_w * (cur_val / max_v))
            col = palette[idx % len(palette)]
            d.text((self._s(120), by), lbl, font=self.f_med, fill=(235, 242, 250, 255))
            d.rounded_rectangle([self._s(120), by + self._s(52), self._s(120) + max_bar_w, by + self._s(98)], radius=max(6, self._s(10)), fill=(24, 32, 48, 210))
            if cur_w > self._s(14):
                d.rounded_rectangle([self._s(120), by + self._s(52), self._s(120) + cur_w, by + self._s(98)], radius=max(6, self._s(10)), fill=col)
            val_txt = f"{cur_val:.1f} {unit}" if val < 100 else f"{cur_val:.0f} {unit}"
            d.text((self._s(120) + max_bar_w + self._s(30), by + self._s(52)), val_txt, font=self.f_med, fill=col)

    def _draw_kpi(self, im: Image.Image, lt: float, dur: float, params: Dict[str, str]) -> None:
        d = ImageDraw.Draw(im)
        title = (params.get("заголовок") or params.get("title") or "КЛЮЧЕВЫЕ ФАКТЫ").upper()[:46]
        spot = (params.get("точка") or params.get("spot") or "АНАЛИЗ ДАННЫХ").upper()[:32]
        raw_cards = params.get("карточки") or params.get("cards") or "СКОРОСТЬ=20 КМ/С; ЭНЕРГИЯ=100 ТЕРРАТОНН; КРАТЕР=180 КМ"

        cards: List[Tuple[str, str]] = []
        for part in re.split(r"[;,]", raw_cards):
            if "=" in part:
                k, v = part.split("=", 1)
                cards.append((k.strip().upper()[:28], v.strip().upper()[:24]))
        if not cards:
            cards = [("ФАКТ 1", "100%"), ("ФАКТ 2", "66 МЛН"), ("ФАКТ 3", "180 КМ")]
        cards = cards[:3]

        p_t = _ease_out_cubic(lt / 0.7)
        d.text((self._s(120), self._s(105)), "АНАЛИТИКА • ФАКТЫ", font=self.f_tag, fill=(255, 110, 95, int(255 * p_t)))
        d.text((self._s(120), self._s(145)), title, font=self.f_title, fill=(245, 248, 255, int(255 * p_t)))
        d.rectangle([self._s(120), self._s(225), self._s(120) + int(self._s(340) * p_t), self._s(231)], fill=(255, 110, 95, 240))

        # Radar rings on right
        rcx, rcy = self._s(1430), self._s(590)
        for ring_i in range(4):
            prog = (lt * 0.55 + ring_i * 0.25) % 1.0
            rad = int(self._s(35) + prog * self._s(310))
            ra = int((1.0 - prog) * 210)
            d.ellipse([rcx - rad, rcy - rad, rcx + rad, rcy + rad], outline=(255, 120, 80, ra), width=max(2, self._s(4)))
        rc_dot = max(8, self._s(20))
        d.ellipse([rcx - rc_dot, rcy - rc_dot, rcx + rc_dot, rcy + rc_dot], fill=(255, 195, 85, 255))
        d.text((rcx - self._s(120), rcy + self._s(335)), spot, font=self.f_sm, fill=(255, 175, 130, 230))

        palette = [(255, 185, 65, 255), (255, 105, 90, 255), (85, 215, 255, 255)]
        for idx, (lbl, val_str) in enumerate(cards):
            p_k = _ease_out_cubic((lt - 0.15 - idx * 0.25) / 0.8)
            ky = self._s(310) + idx * self._s(205)
            kx = int(self._s(120) - (1.0 - p_k) * self._s(55))
            ka = int(p_k * 240)
            col = palette[idx % len(palette)]
            d.rounded_rectangle([kx, ky, kx + self._s(780), ky + self._s(165)], radius=max(8, self._s(16)), fill=(18, 24, 38, ka), outline=col, width=2)
            d.text((kx + self._s(34), ky + self._s(24)), lbl, font=self.f_sm, fill=(185, 200, 220, ka))
            d.text((kx + self._s(34), ky + self._s(66)), val_str, font=self.f_title, fill=col)

    def render_from_cue(self, cue: Dict[str, Any], duration: float, output_path: Path) -> Path:
        """Рендерит один моушн-клип в MP4 на заданную длительность."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        dur = max(3.0, float(duration))
        cue_type = cue.get("type", "KPI")
        params = cue.get("params") or {}

        try:
            from modules.manim_graphics import render_manim_scene

            scene_map = {
                "TIMELINE": "TIMELINE",
                "SCALE": "BAR_COMPARE",
                "BAR_COMPARE": "BAR_COMPARE",
                "CHAPTER": "CHAPTER",
                "KPI": "CHAPTER",
                "MAP": "MAP",
                "QUESTIONS": "QUESTIONS",
            }
            manim_type = scene_map.get(cue_type.upper(), "TIMELINE")
            render_manim_scene(manim_type, params, str(output_path), quality="h")
            return output_path
        except Exception:
            pass

        total_frames = max(1, int(round(dur * self.fps)))

        cmd = [
            self.ff_exe, "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-s", f"{self.w}x{self.h}",
            "-pix_fmt", "rgb24",
            "-r", str(self.fps),
            "-i", "-",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "19",
            "-pix_fmt", "yuv420p",
            "-an",
            str(output_path),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        for fi in range(total_frames):
            t = fi / self.fps
            frame = self._draw_bg(t)
            if cue_type == "TIMELINE":
                self._draw_timeline(frame, t, dur, params)
            elif cue_type == "SCALE":
                self._draw_scale(frame, t, dur, params)
            else:
                self._draw_kpi(frame, t, dur, params)

            fade = 1.0
            if t < 0.25:
                fade = t / 0.25
            elif t > dur - 0.3:
                fade = max(0.0, (dur - t) / 0.3)

            arr = np.asarray(frame.convert("RGB"), dtype=np.uint8)
            if fade < 0.999:
                arr = (arr.astype(np.float32) * fade).astype(np.uint8)
            proc.stdin.write(arr.tobytes())

        proc.stdin.close()
        _, err = proc.communicate()
        if proc.returncode != 0:
            raise RuntimeError(f"MotionGraphics FFmpeg error: {err.decode('utf-8', errors='ignore')[:300]}")
        return output_path
