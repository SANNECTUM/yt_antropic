"""
modules/manim_graphics.py
Векторный рендерер моушн-графики на базе Manim в архивном / пергаментном стиле.
"""

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional


ARCHIVAL_THEME = {
    "bg": "#F4ECD8",        # Тёплый пергамент
    "text": "#2B2118",      # Глубокий тёмно-коричневый
    "muted": "#6E5A47",     # Сепия (подзаголовки, линии)
    "burgundy": "#8B2635",  # Бордовый акцент
    "gold": "#9A7120",      # Античное золото
    "slate": "#3B5978",     # Приглушённый синий
    "card_bg": "#EAE0C8",   # Фон плашек
}


def _find_manim_executable() -> str:
    """Ищет исполняемый файл manim в текущем окружении или PATH."""
    candidates = [
        os.environ.get("MANIM_BIN", ""),
        str(Path(__file__).resolve().parent.parent / ".venv" / "bin" / "manim"),
        str(Path(__file__).resolve().parent.parent / ".venv" / "Scripts" / "manim.exe"),
        "manim",
    ]
    for cand in candidates:
        if cand and (os.path.exists(cand) or cand == "manim"):
            return cand
    return "manim"


def render_manim_scene(
    scene_type: str,
    params: Dict[str, Any],
    output_mp4: str,
    transparent: bool = False,
    quality: str = "h",
) -> str:
    """
    Генерирует временный Manim-скрипт под нужный тип сцены и рендерит его в output_mp4.
    scene_type: CHAPTER | TIMELINE | BAR_COMPARE | SPLIT_LINE
    """
    out_path = Path(output_mp4).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    script_code = _build_scene_script(scene_type.upper(), params, transparent=transparent)

    with tempfile.TemporaryDirectory(prefix="manim_gfx_") as tmpdir:
        tmp_dir = Path(tmpdir)
        script_file = tmp_dir / "scene.py"
        script_file.write_text(script_code, encoding="utf-8")

        manim_bin = _find_manim_executable()
        cmd = [
            manim_bin,
            f"-q{quality}",
            "--media_dir",
            str(tmp_dir / "media"),
            "-o",
            out_path.name,
        ]
        if transparent:
            cmd.append("--transparent")
        cmd.extend([str(script_file), "GeneratedScene"])

        subprocess.run(cmd, check=True)

        # Manim складывает файл в media/videos/scene/<quality>/<output_name>
        rendered = list((tmp_dir / "media").rglob(out_path.name))
        if not rendered:
            raise FileNotFoundError(f"Manim не создал файл {out_path.name}")
        rendered[0].replace(out_path)

    return str(out_path)


def _build_scene_script(scene_type: str, params: Dict[str, Any], transparent: bool = False) -> str:
    bg_line = "" if transparent else f'self.camera.background_color = "{ARCHIVAL_THEME["bg"]}"'

    if scene_type == "CHAPTER":
        num = repr(str(params.get("num", "ГЛАВА 1")))
        title = repr(str(params.get("title", "Исторический обзор")))
        accent = repr(str(params.get("accent", ARCHIVAL_THEME["burgundy"])))
        body = f"""
        badge = Text({num}, font_size=24, color={accent}, weight=BOLD)
        heading = Text({title}, font_size=40, color=THEME["text"], weight=BOLD)
        group = VGroup(badge, heading).arrange(DOWN, buff=0.25)
        self.play(FadeIn(group, shift=UP * 0.2), run_time=0.8)
        self.wait(1.5)
        self.play(FadeOut(group, shift=UP * 0.2), run_time=0.6)
"""
    elif scene_type == "BAR_COMPARE":
        title = repr(str(params.get("title", "Сравнение")))
        items = params.get("items", [("Период 1", 5), ("Период 2", 12)])
        body = f"""
        chart_title = Text({title}, font_size=30, color=THEME["text"], weight=BOLD).to_edge(UP, buff=0.8)
        self.play(FadeIn(chart_title))
        items = {repr(items)}
        colors = [THEME["slate"], THEME["burgundy"], THEME["gold"]]
        max_val = max((v for _, v in items), default=1) or 1
        rows = VGroup()
        for idx, (lbl_txt, val) in enumerate(items):
            c = colors[idx % len(colors)]
            lbl = Text(str(lbl_txt), font_size=22, color=THEME["text"])
            bar = Rectangle(width=max(0.3, (val / max_val) * 6.0), height=0.45, fill_color=c, fill_opacity=0.9, stroke_width=0)
            v_lbl = Text(str(val), font_size=22, color=c, weight=BOLD)
            rows.add(VGroup(lbl, bar, v_lbl).arrange(RIGHT, buff=0.3))
        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.45).move_to(ORIGIN)
        for r in rows:
            self.play(FadeIn(r[0]), GrowFromEdge(r[1], LEFT), FadeIn(r[2]), run_time=0.7)
        self.wait(2.0)
        self.play(FadeOut(chart_title), FadeOut(rows))
"""
    elif scene_type == "MAP":
        title = repr(str(params.get("title", "Карта региона")))
        countries = params.get("countries", ["United States of America", "Mexico"])
        lon_min = float(params.get("lon_min", -123.0))
        lon_max = float(params.get("lon_max", -87.0))
        lat_min = float(params.get("lat_min", 16.0))
        lat_max = float(params.get("lat_max", 39.0))
        geojson_path = repr(str(Path(__file__).resolve().parent.parent / "assets" / "geo" / "countries.geojson"))
        body = f"""
        import json
        from shapely.geometry import shape, box

        lon_min, lon_max = {lon_min}, {lon_max}
        lat_min, lat_max = {lat_min}, {lat_max}

        def proj(lon, lat):
            x = ((lon - lon_min) / (lon_max - lon_min) - 0.5) * 9.8
            y = ((lat - lat_min) / (lat_max - lat_min) - 0.5) * 5.6 - 0.25
            return [x, y, 0.0]

        data = json.loads(open({geojson_path}, encoding="utf-8").read())
        clip_box = box(lon_min, lat_min, lon_max, lat_max)
        title_mob = Text({title}, font_size=30, color=THEME["text"], weight=BOLD).to_edge(UP, buff=0.45)
        self.play(FadeIn(title_mob, shift=UP * 0.15))

        target_countries = {repr(countries)}
        colors = [THEME["slate"], THEME["burgundy"], THEME["gold"]]
        map_group = VGroup()
        for feat in data["features"]:
            name = feat["properties"].get("ADMIN", "")
            if name not in target_countries:
                continue
            geom = shape(feat["geometry"]).intersection(clip_box)
            if geom.is_empty:
                continue
            c = colors[target_countries.index(name) % len(colors)]
            polys = [geom] if geom.geom_type == "Polygon" else list(geom.geoms) if geom.geom_type == "MultiPolygon" else []
            for p in polys:
                pts = [proj(lon, lat) for lon, lat in p.exterior.coords]
                if len(pts) >= 3:
                    map_group.add(Polygon(*pts, color=THEME["text"], stroke_width=2.2, fill_color=c, fill_opacity=0.72))

        self.play(Create(map_group), run_time=1.4)
        self.wait(2.2)
"""
    elif scene_type == "QUESTIONS":
        title = repr(str(params.get("title", "Главные вопросы выпуска")))
        questions = params.get("questions", [
            "1. Как изменилась бы жизнь в США?",
            "2. Стал ли бы СССР вторым Китаем?",
            "3. Что случилось бы с Европой и миром?",
        ])
        body = f"""
        q_title = Text({title}, font_size=34, color=THEME["text"], weight=BOLD).to_edge(UP, buff=0.7)
        self.play(FadeIn(q_title, shift=UP * 0.15))
        questions = {repr(questions)}
        q_group = VGroup()
        for q in questions:
            q_group.add(Text(str(q), font_size=24, color=THEME["burgundy"], weight=BOLD))
        q_group.arrange(DOWN, aligned_edge=LEFT, buff=0.45).move_to(DOWN * 0.2)
        for item in q_group:
            self.play(FadeIn(item, shift=RIGHT * 0.2), run_time=0.7)
            self.wait(0.4)
        self.wait(2.0)
"""
    else:  # TIMELINE по умолчанию
        title = repr(str(params.get("title", "Хронология событий")))
        events = params.get("events", [("1950", "Событие 1"), ("1960", "Событие 2"), ("1970", "Событие 3")])
        body = f"""
        t_title = Text({title}, font_size=32, color=THEME["text"], weight=BOLD).to_edge(UP, buff=0.8)
        self.play(FadeIn(t_title))
        line = Line(LEFT * 5.2, RIGHT * 5.2, color=THEME["muted"], stroke_width=4).shift(DOWN * 0.2)
        self.play(Create(line), run_time=0.9)
        events = {repr(events)}
        colors = [THEME["slate"], THEME["burgundy"], THEME["gold"]]
        n = max(len(events), 1)
        for idx, (yr, desc) in enumerate(events):
            x = -4.2 + (8.4 * idx / max(n - 1, 1)) if n > 1 else 0.0
            c = colors[idx % len(colors)]
            dot = Dot(line.get_center() + RIGHT * x, radius=0.11, color=c)
            y_lbl = Text(str(yr), font_size=22, color=c, weight=BOLD)
            d_lbl = Text(str(desc), font_size=20, color=THEME["text"])
            card = VGroup(y_lbl, d_lbl).arrange(DOWN, buff=0.1)
            if idx % 2 == 0:
                card.next_to(dot, UP, buff=0.45)
                stem = Line(dot.get_top(), card.get_bottom() + DOWN * 0.08, color=c, stroke_width=2)
            else:
                card.next_to(dot, DOWN, buff=0.45)
                stem = Line(dot.get_bottom(), card.get_top() + UP * 0.08, color=c, stroke_width=2)
            self.play(GrowFromCenter(dot), Create(stem), FadeIn(card, shift=UP * 0.15), run_time=0.8)
        self.wait(2.0)
"""

    return f"""from manim import *

THEME = {repr(ARCHIVAL_THEME)}

class GeneratedScene(Scene):
    def construct(self):
        {bg_line}
{body}
"""
