import re
import subprocess
import shutil
from pathlib import Path
from typing import List, Dict, Any, Optional, Callable
import imageio_ffmpeg

class VideoEditor:
    """
    Модуль профессионального авто-монтажа:
    - Собирает видео из фото и видео-футажей под начитку (voiceover).
    - Кинематографичный эффект Кена Бёрнса (Ken Burns / Slow Zoom & Pan).
    - Кадрирование под 16:9 (1920x1080 Full HD).
    - Плавные переходы (Crossfade / Fade).
    - Аппаратная сборка через встроенный FFmpeg.
    """

    def __init__(self):
        self.ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    def get_audio_duration(self, audio_path: Path) -> float:
        """Получает точную длительность аудиофайла в секундах."""
        cmd = [self.ffmpeg_exe, "-i", str(audio_path)]
        p = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", p.stderr)
        if m:
            h, mn, s = m.groups()
            return int(h) * 3600 + int(mn) * 60 + float(s)
        return 0.0

    def get_media_files(self, visuals_dir: Path) -> List[Path]:
        """Собирает и сортирует все доступные фото и видео из папки."""
        valid_exts = {".jpg", ".jpeg", ".png", ".webp", ".mp4"}
        files = [f for f in visuals_dir.iterdir() if f.is_file() and f.suffix.lower() in valid_exts]
        return sorted(files, key=lambda x: x.name)

    def assemble_video(
        self,
        visuals_dir: Path,
        audio_path: Optional[Path] = None,
        output_path: Optional[Path] = None,
        fps: int = 30,
        resolution: str = "1920x1080",
        ken_burns: bool = True,
        clip_duration: Optional[float] = None,
        target_total_duration: Optional[float] = None,
        transition_duration: float = 0.5,
        progress_callback: Optional[Callable[[float, str], None]] = None
    ) -> Path:
        """
        Собирает полноценный готовый ролик из всех визуалов.
        Если передан audio_path — видео подгоняется под хронометраж аудиодорожки.
        Если audio_path=None — каждый кадр длится clip_duration (по умолчанию 6 сек).
        """
        if output_path is None:
            output_path = visuals_dir.parent / "final_video.mp4"

        media_files = self.get_media_files(visuals_dir)
        if not media_files:
            raise ValueError(f"В папке {visuals_dir} не найдено изображений или видео.")

        num_clips = len(media_files)
        has_audio = audio_path is not None and audio_path.exists()

        if has_audio:
            total_duration = self.get_audio_duration(audio_path)
            if total_duration <= 0:
                has_audio = False
                calc_clip_dur = clip_duration or 6.0
                total_duration = calc_clip_dur * num_clips
            else:
                calc_clip_dur = max(3.5, total_duration / num_clips)
        else:
            if clip_duration:
                calc_clip_dur = float(clip_duration)
            elif target_total_duration and target_total_duration > 0:
                calc_clip_dur = max(3.5, target_total_duration / num_clips)
            else:
                calc_clip_dur = 6.0
            total_duration = calc_clip_dur * num_clips

        width, height = [int(x) for x in resolution.split("x")]
        temp_dir = visuals_dir.parent / "temp_assembly"
        temp_dir.mkdir(parents=True, exist_ok=True)

        if progress_callback:
            dur_label = f"под {total_duration/60:.1f} мин речи" if has_audio else f"({calc_clip_dur:.1f} сек/кадр, всего {int(total_duration)} сек)"
            progress_callback(0.05, f"Анализ материалов: {num_clips} кадров {dur_label}...")

        generated_clips: List[Path] = []

        try:
            for idx, media_path in enumerate(media_files):
                clip_out = temp_dir / f"clip_{idx:03d}.mp4"
                is_video = media_path.suffix.lower() == ".mp4"

                if progress_callback:
                    pct = 0.05 + 0.70 * (idx / num_clips)
                    progress_callback(pct, f"Обработка кадра {idx+1}/{num_clips}: {media_path.name}...")

                if is_video:
                    cmd = [
                        self.ffmpeg_exe, "-y",
                        "-i", str(media_path),
                        "-t", str(calc_clip_dur),
                        "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1",
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22",
                        "-pix_fmt", "yuv420p", "-an",
                        str(clip_out)
                    ]
                else:
                    frames = int(calc_clip_dur * fps)
                    if ken_burns:
                        if idx % 2 == 0:
                            zoom_expr = "min(pzoom+0.0008,1.15)"
                            x_expr = "iw/2-(iw/zoom/2)"
                            y_expr = "ih/2-(ih/zoom/2)"
                        else:
                            zoom_expr = "1.08"
                            x_expr = f"iw/2-(iw/zoom/2)+(on/{frames})*30"
                            y_expr = "ih/2-(ih/zoom/2)"

                        vf = (
                            f"scale=4000:-1,"
                            f"zoompan=z='{zoom_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps},"
                            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1"
                        )
                    else:
                        vf = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1"

                    cmd = [
                        self.ffmpeg_exe, "-y",
                        "-loop", "1",
                        "-i", str(media_path),
                        "-t", str(calc_clip_dur),
                        "-vf", vf,
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "22",
                        "-pix_fmt", "yuv420p", "-an",
                        str(clip_out)
                    ]

                p = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
                if clip_out.exists() and clip_out.stat().st_size > 1000:
                    generated_clips.append(clip_out)

            if not generated_clips:
                raise RuntimeError("Не удалось собрать ни одного кадра.")

            # Создаем список конкатенации
            concat_list = temp_dir / "concat_list.txt"
            with open(concat_list, "w", encoding="utf-8") as f:
                for c in generated_clips:
                    f.write(f"file '{c.resolve().as_posix()}'\n")

            if progress_callback:
                progress_callback(0.80, "Склейка всех кадров...")

            raw_video = temp_dir / "raw_video.mp4"
            cmd_concat = [
                self.ffmpeg_exe, "-y",
                "-f", "concat", "-safe", "0",
                "-i", str(concat_list),
                "-c", "copy",
                str(raw_video)
            ]
            subprocess.run(cmd_concat, capture_output=True, text=True, errors="ignore")

            if progress_callback:
                progress_callback(0.90, "Финальный рендеринг...")

            output_path.parent.mkdir(parents=True, exist_ok=True)
            if has_audio:
                cmd_merge = [
                    self.ffmpeg_exe, "-y",
                    "-i", str(raw_video),
                    "-i", str(audio_path),
                    "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "192k",
                    "-map", "0:v:0",
                    "-map", "1:a:0",
                    "-t", str(total_duration),
                    "-pix_fmt", "yuv420p",
                    str(output_path)
                ]
            else:
                # Генерируем с тихой аудиодорожкой, чтобы видео корректно воспроизводилось везде
                cmd_merge = [
                    self.ffmpeg_exe, "-y",
                    "-i", str(raw_video),
                    "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                    "-c:a", "aac", "-b:a", "192k",
                    "-shortest",
                    "-pix_fmt", "yuv420p",
                    str(output_path)
                ]
            subprocess.run(cmd_merge, capture_output=True, text=True, errors="ignore")

            if not output_path.exists() or output_path.stat().st_size < 10000:
                raise RuntimeError("Ошибка при создании финального видеофайла.")

            if progress_callback:
                progress_callback(1.0, f"Готово! Видео успешно смонтировано ({output_path.stat().st_size / (1024*1024):.1f} MB)")

            return output_path

        finally:
            # Очистка временных файлов
            shutil.rmtree(temp_dir, ignore_errors=True)

    def assemble_sleep_lore_timeline(
        self,
        clips_dir: Path,
        audio_path: Path,
        output_path: Path,
        anti_content_id_frame: bool = True,
        bg_image_path: Optional[Path] = None,
        max_clip_dur: Optional[float] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None
    ) -> Path:
        """
        Высокоскоростной сборщик длинных 1-3 часовых роликов (Sleep Lore):
        - Собирает все нарезанные шоты из папки clips/.
        - При включенном anti_content_id_frame: помещает видео в эстетичную рамку (70% экрана)
          поверх тёмного звёздного фона с зеркалированием (hflip), цветокоррекцией,
          лёгким зерном и виньеткой — надёжно обходит блокировки YouTube Content ID!
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # 1. Поиск всех MP4 клипов
        all_clips = sorted([f for f in clips_dir.glob("*.mp4") if f.is_file()])
        if not all_clips:
            raise ValueError(f"В папке {clips_dir} не найдено нарезанных видеоклипов (.mp4).")

        total_audio_sec = self.get_audio_duration(audio_path)
        if total_audio_sec <= 0:
            raise ValueError("Не удалось определить длительность аудиофайла.")

        if progress_callback:
            progress_callback(0.05, f"Анализ {len(all_clips)} клипов под хронометраж {total_audio_sec/60:.1f} мин...")

        # 2. Вычисление длительностей клипов и составление плейлиста
        import random
        rng = random.SystemRandom()
        playlist_clips = []
        current_dur = 0.0

        # Каждый раз новый случайный порядок клипов (при этом кэш оформленных клипов сохраняется)
        shuffled_pool = list(all_clips)
        rng.shuffle(shuffled_pool)

        pool_idx = 0
        est_clip_dur = float(max_clip_dur) if (max_clip_dur and max_clip_dur > 0) else 10.0
        while current_dur < (total_audio_sec + 30.0):
            if pool_idx > 0 and pool_idx % len(shuffled_pool) == 0:
                rng.shuffle(shuffled_pool)
            clip = shuffled_pool[pool_idx % len(shuffled_pool)]
            playlist_clips.append(clip)
            current_dur += est_clip_dur
            pool_idx += 1

        default_bg = Path("assets/sleep_lore_bg.jpg")
        bg_file = bg_image_path if (bg_image_path and bg_image_path.exists()) else (default_bg if default_bg.exists() else None)

        concat_file = output_path.parent / "temp_sleep_concat.txt"

        if anti_content_id_frame and bg_file:
            import hashlib
            # Проверяем доступность аппаратного кодировщика NVIDIA NVENC (RTX 4060 Ti)
            use_nvenc = False
            try:
                enc_res = subprocess.run([self.ffmpeg_exe, "-encoders"], capture_output=True, text=True, errors="ignore", timeout=5)
                if "h264_nvenc" in enc_res.stdout:
                    chk = subprocess.run(
                        [self.ffmpeg_exe, "-y", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"],
                        capture_output=True, timeout=5
                    )
                    use_nvenc = (chk.returncode == 0)
            except Exception:
                use_nvenc = False

            bg_stat = bg_file.stat()
            dur_tag = f"d{max_clip_dur:.1f}" if (max_clip_dur and max_clip_dur > 0) else "full"
            bg_sig = hashlib.md5(f"{bg_file.name}|{bg_stat.st_size}|{int(bg_stat.st_mtime)}|85_bright_v2|{dur_tag}".encode()).hexdigest()[:10]
            framed_dir = output_path.parent / "render" / f"framed_clips_{bg_sig}"
            framed_dir.mkdir(parents=True, exist_ok=True)

            v_codec_args = (
                ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23"]
                if use_nvenc
                else ["-c:v", "libx264", "-preset", "superfast", "-crf", "23", "-threads", "0"]
            )
            filter_complex = (
                "[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080[bg];"
                "[1:v]scale=1632:918:force_original_aspect_ratio=increase,crop=1632:918,"
                "crop=iw*0.92:ih*0.92,scale=1632:918,hflip,"
                "eq=contrast=1.06:brightness=0.06:saturation=0.92:gamma=1.15,"
                "vignette=PI/7[fg];"
                "[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1[vout]"
            )

            # Определяем уникальные клипы, реально попавшие в плейлист
            unique_needed = list(dict.fromkeys(playlist_clips))
            framed_map: Dict[Path, Path] = {}
            total_u = len(unique_needed)

            for idx, src_clip in enumerate(unique_needed):
                framed_clip = framed_dir / src_clip.name
                if not (framed_clip.exists() and framed_clip.stat().st_size > 10000):
                    if progress_callback:
                        progress_callback(0.10 + 0.70 * (idx / max(total_u, 1)),
                                          f"Оформление клипа {idx+1}/{total_u} ({'RTX GPU' if use_nvenc else 'CPU'}): {src_clip.name}")
                    trim_args = ["-t", f"{max_clip_dur:.2f}"] if (max_clip_dur and max_clip_dur > 0) else []
                    bake_cmd = [
                        self.ffmpeg_exe, "-y",
                        "-loop", "1", "-framerate", "24", "-i", str(bg_file),
                        *trim_args,
                        "-i", str(src_clip),
                        "-filter_complex", filter_complex,
                        "-map", "[vout]",
                        *v_codec_args,
                        "-r", "24",
                        "-video_track_timescale", "12288",
                        "-pix_fmt", "yuv420p",
                        "-an",
                        "-shortest",
                        str(framed_clip)
                    ]
                    subprocess.run(bake_cmd, capture_output=True, errors="ignore")
                if framed_clip.exists() and framed_clip.stat().st_size > 10000:
                    framed_map[src_clip] = framed_clip

            final_playlist = [framed_map[c] for c in playlist_clips if c in framed_map]
            if not final_playlist:
                raise RuntimeError("Не удалось подготовить клипы с фоном.")

            lines = [f"file '{c.resolve().as_posix()}'" for c in final_playlist]
            concat_file.write_text("\n".join(lines), encoding="utf-8")

            if progress_callback:
                progress_callback(0.85, f"Мгновенная склейка {len(final_playlist)} клипов (Stream Copy)...")

            # Финальная склейка без перекодирования (-c:v copy) — занимает ~10-20 секунд!
            cmd = [
                self.ffmpeg_exe, "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_file),
                "-i", str(audio_path),
                "-c:v", "copy",
                "-c:a", "aac",
                "-b:a", "192k",
                "-shortest",
                str(output_path)
            ]
        else:
            # 4B. Классическая полноэкранная сборка (без рамки)
            lines = [f"file '{c.resolve().as_posix()}'" for c in playlist_clips]
            concat_file.write_text("\n".join(lines), encoding="utf-8")
            if progress_callback:
                progress_callback(0.30, f"Склейка {len(playlist_clips)} фрагментов...")
            cmd = [
                self.ffmpeg_exe, "-y",
                "-f", "concat",
                "-safe", "0",
                "-i", str(concat_file),
                "-i", str(audio_path),
                "-c:v", "libx264",
                "-preset", "veryfast",
                "-crf", "22",
                "-c:a", "aac",
                "-b:a", "192k",
                "-pix_fmt", "yuv420p",
                "-shortest",
                str(output_path)
            ]

        try:
            res = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
            if res.returncode != 0 or not output_path.exists():
                raise RuntimeError(f"FFmpeg ошибка сборки: {res.stderr[:400]}")

            if progress_callback:
                size_mb = output_path.stat().st_size / (1024 * 1024)
                progress_callback(1.0, f"Готово! 2-часовое видео собрано: {size_mb:.1f} MB")

            return output_path
        finally:
            concat_file.unlink(missing_ok=True)

    def assemble_art_slideshow_timeline(
        self,
        arts_dir: Path,
        audio_path: Path,
        output_path: Path,
        slide_duration_sec: float = 16.0,
        bg_image_path: Optional[Path] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None
    ) -> Path:
        """
        Собирает 1-3 часовое видео из статичных артов/иллюстраций (0% Content ID):
        - Каждый арт аккуратно вписывается в 1632x918 (с размытым фоном для портретов, без обрезки голов).
        - На RTX 4060 Ti (h264_nvenc) рендерится 16-сек плавный зум (Ken Burns) поверх звёздного фона.
        - Кэшируется в render/art_clips_<sig>/ и склеивается в финал через мгновенный Stream Copy.
        """
        from PIL import Image, ImageFilter
        import hashlib
        import random

        output_path.parent.mkdir(parents=True, exist_ok=True)
        art_files = sorted([
            f for f in arts_dir.iterdir()
            if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
        ])
        if not art_files:
            raise ValueError(f"В папке {arts_dir} нет иллюстраций/артов.")

        total_audio_sec = self.get_audio_duration(audio_path)
        if total_audio_sec <= 0:
            raise ValueError("Не удалось определить длительность аудиофайла.")

        default_bg = Path("assets/sleep_lore_bg.jpg")
        bg_file = bg_image_path if (bg_image_path and bg_image_path.exists()) else (default_bg if default_bg.exists() else None)

        # Проверяем NVENC
        use_nvenc = False
        try:
            chk = subprocess.run(
                [self.ffmpeg_exe, "-y", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"],
                capture_output=True, timeout=5
            )
            use_nvenc = (chk.returncode == 0)
        except Exception:
            use_nvenc = False

        v_codec_args = (
            ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "22"]
            if use_nvenc
            else ["-c:v", "libx264", "-preset", "superfast", "-crf", "22", "-threads", "0"]
        )

        bg_sig = hashlib.md5(f"{bg_file.name if bg_file else 'nobg'}|{int(slide_duration_sec)}|art_kb_v1".encode()).hexdigest()[:10]
        art_cache_dir = output_path.parent / "render" / f"art_clips_{bg_sig}"
        art_cache_dir.mkdir(parents=True, exist_ok=True)

        frames_count = max(48, int(round(slide_duration_sec * 24)))
        baked_clips: List[Path] = []
        total_a = len(art_files)

        for idx, art_p in enumerate(art_files):
            clip_out = art_cache_dir / f"{art_p.stem}.mp4"
            if not (clip_out.exists() and clip_out.stat().st_size > 10000):
                if progress_callback:
                    progress_callback(
                        0.08 + 0.72 * (idx / max(1, total_a)),
                        f"Анимация арта {idx+1}/{total_a} ({'RTX GPU' if use_nvenc else 'CPU'}): {art_p.name}"
                    )
                prep_jpg = art_cache_dir / f"_prep_{art_p.stem}.jpg"
                im = Image.open(art_p).convert("RGB")
                tw, th = 1632, 918
                if im.width / max(1, im.height) >= 1.35:
                    # Горизонтальный арт — аккуратно заполняем 1632x918
                    scale = max(tw / im.width, th / im.height)
                    nw, nh = int(im.width * scale), int(im.height * scale)
                    im_r = im.resize((nw, nh), Image.Resampling.LANCZOS)
                    left = (nw - tw) // 2
                    top = max(0, (nh - th) // 3)
                    canvas = im_r.crop((left, top, left + tw, top + th))
                else:
                    # Вертикальный/квадратный портрет — размытый тёмный фон + чёткий арт по центру без обрезки
                    scale_bg = max(tw / im.width, th / im.height)
                    bg_r = im.resize((int(im.width * scale_bg), int(im.height * scale_bg)), Image.Resampling.LANCZOS)
                    bl = (bg_r.width - tw) // 2
                    bt = (bg_r.height - th) // 2
                    canvas = bg_r.crop((bl, bt, bl + tw, bt + th)).filter(ImageFilter.GaussianBlur(28))
                    # Чуть притемняем размытый фон
                    canvas = Image.blend(canvas, Image.new("RGB", (tw, th), (8, 10, 16)), 0.45)
                    scale_fg = min(tw / im.width, th / im.height)
                    fg_r = im.resize((int(im.width * scale_fg), int(im.height * scale_fg)), Image.Resampling.LANCZOS)
                    canvas.paste(fg_r, ((tw - fg_r.width) // 2, (th - fg_r.height) // 2))
                canvas.save(prep_jpg, format="JPEG", quality=94)

                kb_filter = (
                    f"scale=2448:1377,zoompan=z='min(zoom+0.00022,1.08)':"
                    f"d={frames_count}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1632x918:fps=24,"
                    f"eq=contrast=1.04:brightness=0.02:gamma=1.06,vignette=PI/7"
                )
                if bg_file:
                    fc = (
                        f"[0:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080[bg];"
                        f"[1:v]{kb_filter}[fg];"
                        f"[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1[vout]"
                    )
                    bake_cmd = [
                        self.ffmpeg_exe, "-y",
                        "-loop", "1", "-framerate", "24", "-t", f"{slide_duration_sec:.2f}", "-i", str(bg_file),
                        "-i", str(prep_jpg),
                        "-filter_complex", fc,
                        "-map", "[vout]",
                        *v_codec_args,
                        "-r", "24", "-video_track_timescale", "12288", "-pix_fmt", "yuv420p", "-an",
                        str(clip_out)
                    ]
                else:
                    bake_cmd = [
                        self.ffmpeg_exe, "-y",
                        "-i", str(prep_jpg),
                        "-vf", f"{kb_filter},scale=1920:1080",
                        *v_codec_args,
                        "-r", "24", "-video_track_timescale", "12288", "-pix_fmt", "yuv420p", "-an",
                        str(clip_out)
                    ]
                subprocess.run(bake_cmd, capture_output=True, errors="ignore")
                prep_jpg.unlink(missing_ok=True)

            if clip_out.exists() and clip_out.stat().st_size > 10000:
                baked_clips.append(clip_out)

        if not baked_clips:
            raise RuntimeError("Не удалось анимировать ни одного арта для сборки.")

        rng = random.SystemRandom()
        shuffled = list(baked_clips)
        rng.shuffle(shuffled)

        playlist: List[Path] = []
        cur_d = 0.0
        i_p = 0
        while cur_d < (total_audio_sec + slide_duration_sec):
            if i_p > 0 and i_p % len(shuffled) == 0:
                rng.shuffle(shuffled)
            playlist.append(shuffled[i_p % len(shuffled)])
            cur_d += slide_duration_sec
            i_p += 1

        concat_file = output_path.parent / "temp_art_concat.txt"
        with open(concat_file, "w", encoding="utf-8") as f:
            for c_p in playlist:
                clean_p = str(c_p.resolve()).replace("\\", "/")
                f.write(f"file '{clean_p}'\n")

        if progress_callback:
            progress_callback(0.88, f"Мгновенная склейка {len(playlist)} живых артов (Stream Copy)...")

        cmd = [
            self.ffmpeg_exe, "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-i", str(audio_path),
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
            str(output_path)
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
            if res.returncode != 0 or not output_path.exists():
                raise RuntimeError(f"FFmpeg ошибка склейки артов: {res.stderr[:400]}")
            if progress_callback:
                size_mb = output_path.stat().st_size / (1024 * 1024)
                progress_callback(1.0, f"Готово! Видео из живых артов собрано: {size_mb:.1f} MB")
            return output_path
        finally:
            concat_file.unlink(missing_ok=True)
