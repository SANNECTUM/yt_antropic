import os
import re
import subprocess
from pathlib import Path
from typing import List, Dict, Any, Optional, Callable, Tuple
import imageio_ffmpeg
import cv2
import numpy as np

try:
    from scenedetect import open_video, SceneManager
    from scenedetect.detectors import ContentDetector
    SCENEDETECT_AVAILABLE = True
except ImportError:
    SCENEDETECT_AVAILABLE = False


class SceneChopper:
    """
    Интеллектуальный модуль нарезки полнометражных фильмов (2–4 часа) на атмосферные шоты для Sleep Lore:
    - Быстрый равномерный проход по всему хронометражу фильма (без многочасового декодирования).
    - Автоматический пропуск студийных заставок в начале (первые 4%) и финальных титров (последние 10%).
    - Проверка чистоты кадра: отсеивает черные экраны и резкие монтажные склейки внутри клипа.
    - Очищает от оригинального звука (-an) и встроенных субтитров (-sn).
    - Применяет аппаратную защиту от YouTube Content ID (Warner Bros / New Line Cinema):
      * Легкий Slow-Motion (0.85x)
      * Атмосферная ночная цветокоррекция (глубокий контраст, мягкие тени)
      * Масштабирование с обрезкой черных кинополос (2.39:1 -> 16:9 Full HD) и зумом 1.05x
    - Не перезаписывает клипы при нарезке нескольких фильмов подряд (уникальные имена по фильму).
    """

    VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v"}

    CATEGORIES = {
        "general": "Общие кинематографичные планы со всего фильма",
        "nature": "Пейзажи и природа (горы, леса, реки)",
        "travel": "Поход и путешествие (дорога, шаг, караван)",
        "rivendell": "Эльфы и замки (Ривенделл, Лориэн, башни)",
        "campfire": "Костёр, ночь и пламя (отдых у огня, свечи)",
        "mordor": "Тьма, крепости и пустоши (Мордор, Барад-Дур, пепел)",
        "moria": "Подземелья и гномы (Мория, залы, шахты)",
        "battle": "Битвы и войска (масштабные армии, доспехи)",
    }

    def __init__(self):
        self.ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    @staticmethod
    def clean_user_path(raw_path: str) -> Path:
        """Очищает путь, скопированный в Windows через 'Копировать как путь' (убирает кавычки и пробелы)."""
        cleaned = raw_path.strip().strip('"').strip("'")
        return Path(cleaned)

    @classmethod
    def find_movies_in_dir(cls, folder: Path) -> List[Path]:
        """Находит все видеофайлы фильмов в указанной папке."""
        if not folder.exists() or not folder.is_dir():
            return []
        movies = [
            f for f in folder.iterdir()
            if f.is_file() and f.suffix.lower() in cls.VIDEO_EXTENSIONS and f.stat().st_size > 5 * 1024 * 1024
        ]
        return sorted(movies, key=lambda p: p.name.lower())

    def get_video_duration(self, video_path: Path) -> float:
        """Получает длительность исходного видеофайла в секундах."""
        cmd = [self.ffmpeg_exe, "-i", str(video_path), "-f", "null", "-"]
        # FFmpeg печатает метаданные сразу в заголовке stderr, долго ждать не нужно
        cmd_probe = [self.ffmpeg_exe, "-i", str(video_path)]
        p = subprocess.run(cmd_probe, capture_output=True, text=True, errors="ignore")
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", p.stderr)
        if m:
            h, mn, s = m.groups()
            return int(h) * 3600 + int(mn) * 60 + float(s)
        return 0.0

    def detect_active_crop(self, video_path: Path, sample_sec: float) -> Optional[str]:
        """
        Определяет черные полосы сверху и снизу (формат 2.39:1 в фильмах Властелин Колец / Хоббит),
        чтобы при масштабировании кадр заполнял весь экран 16:9 без черных рамок.
        """
        cmd = [
            self.ffmpeg_exe,
            "-ss", f"{sample_sec:.1f}",
            "-t", "2",
            "-i", str(video_path),
            "-vf", "cropdetect=24:16:0",
            "-f", "null",
            "-"
        ]
        p = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
        crops = re.findall(r"crop=(\d+:\d+:\d+:\d+)", p.stderr)
        if crops:
            # Берем наиболее частый/последний замер
            w, h, x, y = [int(v) for v in crops[-1].split(":")]
            if w >= 640 and h >= 360:
                return f"crop={w}:{h}:{x}:{y}"
        return None

    def _find_clean_window_opencv(
        self,
        cap: cv2.VideoCapture,
        fps: float,
        target_sec: float,
        needed_dur: float
    ) -> Optional[Tuple[float, float]]:
        """
        Прыгает в точку target_sec фильма через быстрый seek и ищет непрерывный
        чистый план длиной needed_dur (без черного экрана и резких склеек).
        """
        cap.set(cv2.CAP_PROP_POS_MSEC, target_sec * 1000.0)
        ok, prev_frame = cap.read()
        if not ok or prev_frame is None:
            return None

        # Уменьшаем для молниеносного анализа яркости и склеек
        prev_small = cv2.resize(prev_frame, (160, 90))
        prev_gray = cv2.cvtColor(prev_small, cv2.COLOR_BGR2GRAY)

        # Проверяем до 25 секунд вперед в поисках чистого плана без склейки
        step_frames = max(1, int(fps * 0.5))  # проверяем каждые 0.5 сек
        max_steps = int(26.0 / 0.5)

        seg_start = target_sec
        current_time = target_sec

        for _ in range(max_steps):
            for _ in range(step_frames - 1):
                if not cap.grab():
                    break
            ok, frame = cap.read()
            if not ok or frame is None:
                break

            current_time += step_frames / fps
            small = cv2.resize(frame, (160, 90))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            mean_brightness = float(np.mean(gray))
            diff = float(np.mean(cv2.absdiff(gray, prev_gray)))
            prev_gray = gray

            # Если кадр слишком черный (титры/затемнение) или произошла резкая смена плана — начинаем отсчет заново
            if mean_brightness < 10.0 or diff > 28.0:
                seg_start = current_time
                continue

            if (current_time - seg_start) >= needed_dur:
                # Отступаем 0.2с от начала плана для чистоты склейки
                return (seg_start + 0.2, needed_dur - 0.2)

        return None

    def detect_scenes_smart(
        self,
        video_path: Path,
        min_scene_len_sec: float = 5.0,
        max_scene_len_sec: float = 11.0,
        target_clips: int = 40,
        skip_start_sec: Optional[float] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None
    ) -> List[Tuple[float, float]]:
        """
        Быстро находит чистые атмосферные сцены равномерно по всему фильму.
        Для коротких роликов (<15 мин) использует классический PySceneDetect,
        для полнометражных фильмов (1–4 часа) — мгновенный равномерный сэмплинг по всему сюжету.
        """
        total_dur = self.get_video_duration(video_path)
        if total_dur <= 0:
            raise RuntimeError(f"Не удалось прочитать длительность видео: {video_path.name}")

        # Для коротких видео (<15 мин) используем полный проход scenedetect
        if total_dur < 900 and SCENEDETECT_AVAILABLE:
            video = open_video(str(video_path))
            fps = video.frame_rate or 24.0
            scene_manager = SceneManager()
            scene_manager.add_detector(ContentDetector(threshold=27.0, min_scene_len=int(min_scene_len_sec * fps)))
            scene_manager.detect_scenes(video)
            raw_scenes = scene_manager.get_scene_list()
            results = []
            for s, e in raw_scenes:
                dur = e.get_seconds() - s.get_seconds()
                if dur >= min_scene_len_sec:
                    results.append((s.get_seconds(), min(dur, max_scene_len_sec)))
                if len(results) >= target_clips:
                    break
            return results

        # Для полнометражных фильмов и марафонов: разумный отступ (не более 5 мин по краям, либо ручной skip_start_sec)
        if skip_start_sec is not None and skip_start_sec > 0:
            usable_start = float(skip_start_sec)
        else:
            usable_start = min(300.0, max(60.0, total_dur * 0.04))
        usable_end = max(usable_start + 60.0, total_dur - min(360.0, total_dur * 0.05))
        if usable_end <= usable_start + 60.0:
            usable_start = 10.0
            usable_end = max(20.0, total_dur - 10.0)

        usable_span = usable_end - usable_start
        # Берем с запасом 2.5x точек сэмплинга, чтобы на тёмных фильмах (Гарри Поттер) набрать 100% заказанных шотов
        sample_points_count = int(target_clips * 2.5) + 12
        step_sec = usable_span / max(1, sample_points_count)

        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 1 or fps > 120:
            fps = 24.0

        found_windows: List[Tuple[float, float]] = []
        try:
            for i in range(sample_points_count):
                if len(found_windows) >= target_clips:
                    break

                probe_sec = usable_start + i * step_sec
                # Чередуем длительность планов от 6 до 11 сек для живого медитативного ритма
                desired_dur = min_scene_len_sec + ((i * 1.7) % max(1.0, (max_scene_len_sec - min_scene_len_sec)))

                if progress_callback and i % 3 == 0:
                    progress_callback(
                        len(found_windows),
                        target_clips,
                        f"Поиск чистых планов по фильму ({int(probe_sec // 60)} мин / {int(total_dur // 60)} мин)..."
                    )

                win = self._find_clean_window_opencv(cap, fps, probe_sec, desired_dur)
                if win:
                    found_windows.append(win)
        finally:
            cap.release()

        # Резерв: если OpenCV не смог прочитать редкий кодек MKV, равномерно берем таймкоды через FFmpeg
        if not found_windows:
            step_fallback = usable_span / max(1, target_clips)
            for i in range(target_clips):
                t_start = usable_start + i * step_fallback
                dur = min_scene_len_sec + (i % 4) * 1.5
                found_windows.append((t_start, min(dur, max_scene_len_sec)))

        return found_windows

    def extract_and_transform_clip(
        self,
        video_path: Path,
        start_sec: float,
        duration_sec: float,
        output_clip_path: Path,
        apply_anti_content_id: bool = True,
        slow_motion_factor: float = 0.85,
        active_crop: Optional[str] = None,
        crop_top_right_watermark: bool = False
    ) -> bool:
        """
        Вырезает фрагмент без звука и субтитров, убирает черные полосы 2.39:1
        и применяет анти-Content ID фильтры.
        """
        output_clip_path.parent.mkdir(parents=True, exist_ok=True)

        vf_filters = []
        if active_crop:
            vf_filters.append(active_crop)

        if apply_anti_content_id:
            pts_mult = 1.0 / slow_motion_factor if slow_motion_factor > 0 else 1.0
            vf_filters.extend([
                # 1. Заполнение 16:9 Full HD без черных полос
                "scale=1920:1080:force_original_aspect_ratio=increase",
                "crop=1920:1080",
                # 2. Зум 1.12x + зеркальное отражение (при crop_top_right_watermark смещаем кроп, чтобы физически срезать логотип сверху справа)
                "crop=iw*0.88:ih*0.88:0:ih*0.12" if crop_top_right_watermark else "crop=iw*0.88:ih*0.88",
                "scale=1920:1080",
                "hflip",
                # 3. Плавный Slow-Motion (меняет тайминги смены кадров)
                f"setpts={pts_mult:.3f}*PTS",
                "fps=24",
                # 4. Слегка осветляем тени, чтобы тёмные сцены оставались хорошо читаемыми
                "eq=contrast=1.05:brightness=0.02:saturation=0.92:gamma=1.05",
                "setsar=1"
            ])
        else:
            vf_filters.extend([
                "scale=1920:1080:force_original_aspect_ratio=increase",
                "crop=1920:1080",
                "fps=24",
                "setsar=1"
            ])

        filter_str = ",".join(vf_filters)

        use_nvenc = getattr(self, "_use_nvenc", None)
        if use_nvenc is None:
            use_nvenc = False
            try:
                chk = subprocess.run(
                    [self.ffmpeg_exe, "-y", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"],
                    capture_output=True, timeout=5
                )
                use_nvenc = (chk.returncode == 0)
            except Exception:
                use_nvenc = False
            self._use_nvenc = use_nvenc

        v_enc = ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "22"] if use_nvenc else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"]

        cmd = [
            self.ffmpeg_exe,
            "-y",
            "-ss", f"{start_sec:.3f}",
            "-t", f"{duration_sec:.3f}",
            "-i", str(video_path),
            "-map", "0:v:0",
            "-vf", filter_str,
            "-an",  # Полностью удаляем оригинальную звуковую дорожку фильма
            "-sn",  # Удаляем вшитые потоки субтитров из MKV
            *v_enc,
            "-pix_fmt", "yuv420p",
            str(output_clip_path)
        ]

        res = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
        return res.returncode == 0 and output_clip_path.exists() and output_clip_path.stat().st_size > 10000

    def generate_thumbnail(self, clip_path: Path, thumb_path: Path) -> bool:
        """Создает стоп-кадр из нарезанного клипа для галереи предпросмотра."""
        cmd = [
            self.ffmpeg_exe,
            "-y",
            "-ss", "00:00:01",
            "-i", str(clip_path),
            "-vframes", "1",
            "-vf", "scale=480:270",
            str(thumb_path)
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
        return res.returncode == 0 and thumb_path.exists()

    @staticmethod
    def _make_movie_slug(video_path: Path) -> str:
        raw = re.sub(r"[^a-zA-Zа-яА-Я0-9]+", "_", video_path.stem).strip("_").lower()
        return raw[:20] if raw else "movie"

    def batch_chop_movie(
        self,
        video_path: Path,
        output_dir: Path,
        min_clip_len: float = 5.5,
        max_clip_len: float = 11.5,
        max_total_clips: int = 50,
        apply_anti_content_id: bool = True,
        category: str = "general",
        skip_start_sec: Optional[float] = None,
        crop_top_right_watermark: bool = False,
        progress_callback: Optional[Callable[[int, int, str], None]] = None
    ) -> List[Dict[str, Any]]:
        """
        Полный конвейер для одного фильма:
        1. Определяет черные кинополосы (2.39:1).
        2. Равномерно находит чистые планы по всему фильму (без титров и склеек).
        3. Вырезает клипы в 1080p с защитой от Content ID и уникальными именами.
        """
        output_dir.mkdir(parents=True, exist_ok=True)
        thumbs_dir = output_dir / "thumbs"
        thumbs_dir.mkdir(parents=True, exist_ok=True)

        total_dur = self.get_video_duration(video_path)
        probe_crop_sec = max(skip_start_sec + 60.0, 120.0) if (skip_start_sec and skip_start_sec > 0) else max(120.0, total_dur * 0.25)
        active_crop = self.detect_active_crop(video_path, min(probe_crop_sec, max(30.0, total_dur * 0.5)))

        windows = self.detect_scenes_smart(
            video_path=video_path,
            min_scene_len_sec=min_clip_len,
            max_scene_len_sec=max_clip_len,
            target_clips=max_total_clips,
            skip_start_sec=skip_start_sec,
            progress_callback=progress_callback
        )

        movie_slug = self._make_movie_slug(video_path)
        existing_count = len(list(output_dir.glob("*.mp4")))

        created_clips: List[Dict[str, Any]] = []
        total_to_cut = len(windows)

        for idx, (s_start, clip_dur) in enumerate(windows):
            seq_num = existing_count + len(created_clips) + 1
            clip_name = f"clip_{seq_num:04d}_{category}_{movie_slug}.mp4"
            clip_path = output_dir / clip_name
            thumb_path = thumbs_dir / f"{clip_path.stem}.jpg"

            if progress_callback:
                progress_callback(
                    idx + 1,
                    total_to_cut,
                    f"[{video_path.name[:25]}] Кадр #{len(created_clips)+1}/{total_to_cut} (таймкод {int(s_start//60)}м {int(s_start%60)}с)"
                )

            success = self.extract_and_transform_clip(
                video_path=video_path,
                start_sec=s_start,
                duration_sec=clip_dur,
                output_clip_path=clip_path,
                apply_anti_content_id=apply_anti_content_id,
                slow_motion_factor=0.85 if apply_anti_content_id else 1.0,
                active_crop=active_crop,
                crop_top_right_watermark=crop_top_right_watermark
            )

            if success:
                self.generate_thumbnail(clip_path, thumb_path)
                created_clips.append({
                    "index": seq_num,
                    "filename": clip_name,
                    "path": str(clip_path),
                    "thumb_path": str(thumb_path) if thumb_path.exists() else None,
                    "duration": clip_dur * (1.0 / 0.85 if apply_anti_content_id else 1.0),
                    "category": category,
                    "movie": video_path.name,
                    "start_time_in_movie": s_start
                })

        return created_clips
