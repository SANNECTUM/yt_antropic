import json
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import imageio_ffmpeg

import config
from modules.ambient_mixer import AmbientMixer
from modules.llm_client import GeminiClient
from modules.lore_script_generator import LoreScriptGenerator
from modules.project_manager import ProjectManager
from modules.thumbnail_generator import (
    create_sleep_lore_thumb_1_dual,
    create_sleep_lore_thumb_3_hero,
    create_ussr_doc_thumb,
)
from modules.tts_synthesizer import TTSSynthesizer
from modules.ussr_photo_library import USSRPhotoLibrary
from modules.video_editor import VideoEditor
from modules.voicestudio_client import VoiceStudioClient


class SleepLoreAutopilotRunner:
    """Сквозной автопилот Sleep Lore / СССР-документалок: Сценарий → Фото → Озвучка → Монтаж → Обложка + Shorts."""

    def __init__(self, pm: ProjectManager, model_name: Optional[str] = None):
        self.pm = pm
        self.model_name = model_name
        self.client = GeminiClient(model_name=model_name)
        self.lore_gen = LoreScriptGenerator(self.client)
        self.editor = VideoEditor()

    def _emit(
        self,
        cb: Optional[Callable[[float, str], None]],
        pct: float,
        msg: str,
    ) -> None:
        if cb:
            cb(max(0.0, min(1.0, pct)), msg)

    def _collect_context(self, subject: str, outline: List[Dict[str, Any]]) -> str:
        parts: List[str] = []
        if outline:
            parts.append(json.dumps(outline, ensure_ascii=False, indent=2))
        for ch_f in sorted(self.pm.chapters_dir.glob("chapter_*.txt"))[:4]:
            txt = ch_f.read_text(encoding="utf-8", errors="ignore").strip()
            if txt:
                parts.append(f"--- {ch_f.stem} ---\n{txt[:1800]}")
        if not parts and subject.strip():
            parts.append(subject.strip())
        return "\n\n".join(parts)

    def _step_script(
        self,
        subject: str,
        num_chapters: int,
        resume_existing: bool,
        lang: str,
        cb: Optional[Callable[[float, str], None]],
    ) -> List[Dict[str, Any]]:
        self._emit(cb, 0.03, f"📜 Шаг 1/6 ({lang.upper()}): Составляю план глав...")
        outline_file = self.pm.project_dir / "lore_outline.json"
        outline: List[Dict[str, Any]] = []
        if resume_existing and outline_file.exists():
            try:
                loaded = json.loads(outline_file.read_text(encoding="utf-8"))
                if isinstance(loaded, list) and len(loaded) == num_chapters:
                    outline = loaded
            except Exception:
                outline = []

        reused_outline = bool(outline)
        if not outline:
            # Новый план (или изменилось число глав): очищаем старые главы и их аудио, чтобы не смешать
            for old_ch in self.pm.chapters_dir.glob("chapter_*.txt"):
                old_ch.unlink(missing_ok=True)
            for old_mp3 in (self.pm.audio_dir / "chapters").glob("chapter_*.mp3"):
                old_mp3.unlink(missing_ok=True)
            outline = self.lore_gen.generate_outline(subject, num_chapters=num_chapters, lang=lang)
            outline_file.write_text(json.dumps(outline, ensure_ascii=False, indent=2), encoding="utf-8")

        total = max(1, len(outline))
        prev_tail = ""
        full_parts: List[str] = []

        for idx, ch in enumerate(outline):
            ch_num = int(ch.get("chapter_number", idx + 1))
            ch_file = self.pm.chapters_dir / f"chapter_{ch_num:02d}.txt"
            self._emit(cb, 0.05 + 0.17 * (idx / total), f"✍️ Шаг 1/6 ({lang.upper()}): Глава {idx + 1}/{total} — {ch.get('title', '')}...")

            text = ""
            if resume_existing and reused_outline and ch_file.exists():
                text = ch_file.read_text(encoding="utf-8", errors="ignore").strip()

            if not text:
                text = self.lore_gen.generate_chapter_content(
                    subject=subject,
                    chapter_info=ch,
                    full_outline=outline,
                    previous_chapter_summary=prev_tail,
                    lang=lang,
                )
                ch_file.write_text(text, encoding="utf-8")

            prev_tail = text[-1200:]
            ch_prefix = "Capítulo" if lang == "es" else "Глава"
            full_parts.append(f"## {ch_prefix} {ch_num}. {ch.get('title', '')}\n\n{text}")

        self.pm.save_script("\n\n".join(full_parts))
        return outline

    def _step_voice_and_ambient(
        self,
        voice_id: str,
        vs_speed: float,
        vs_steps: int,
        vs_denoise: bool,
        ambient_preset: str,
        ambient_vol_pct: int,
        resume_existing: bool,
        lang: str,
        cb: Optional[Callable[[float, str], None]],
    ) -> Path:
        self._emit(cb, 0.24, f"🎙️ Шаг 2/6 ({lang.upper()}): Проверка движка озвучки (VoiceStudio)...")
        ch_files = sorted(self.pm.chapters_dir.glob("chapter_*.txt"))
        if not ch_files:
            raise ValueError("Нет текстовых глав для озвучки.")

        chapters_audio_dir = self.pm.audio_dir / "chapters"
        chapters_audio_dir.mkdir(parents=True, exist_ok=True)

        vs_client = VoiceStudioClient()
        use_vs = vs_client.is_running()
        edge_voice = "es-ES-AlvaroNeural" if lang == "es" else "ru-RU-DmitryNeural"
        edge_tts = None if use_vs else TTSSynthesizer(voice=edge_voice, rate="-5%")

        chapter_mp3s: List[Path] = []
        total = len(ch_files)
        for idx, ch_txt in enumerate(ch_files):
            ch_mp3 = chapters_audio_dir / f"{ch_txt.stem}.mp3"
            if resume_existing and ch_mp3.exists() and ch_mp3.stat().st_size > 5000:
                chapter_mp3s.append(ch_mp3)
                continue

            raw_txt = ch_txt.read_text(encoding="utf-8", errors="ignore").strip()
            if not raw_txt:
                continue

            base_pct = 0.25 + 0.30 * (idx / max(1, total))
            span_pct = 0.30 / max(1, total)

            def _tts_cb(curr: int, tot: int, preview: str, b=base_pct, s=span_pct, i=idx):
                frac = curr / max(1, tot)
                self._emit(cb, b + s * frac, f"🎙️ Шаг 2/6 ({lang.upper()}) [Глава {i + 1}/{total}]: {preview[:60]}")

            if use_vs:
                vs_client.synthesize_to_file(
                    text=raw_txt,
                    output_path=ch_mp3,
                    voice_sample_name=voice_id,
                    language=lang,
                    speed=vs_speed,
                    num_step=vs_steps,
                    denoise=vs_denoise,
                    resume_cache=True,
                    progress_callback=_tts_cb,
                )
            else:
                edge_tts.synthesize_to_file(raw_txt, ch_mp3, progress_callback=_tts_cb)
            chapter_mp3s.append(ch_mp3)

        if not chapter_mp3s:
            raise RuntimeError("Не удалось озвучить ни одной главы.")

        self._emit(cb, 0.56, "🔗 Шаг 2/6: Склейка озвученных глав в единую аудиокнигу...")
        out_full = self.pm.audio_dir / "sleep_lore_narration_full.mp3"
        ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        concat_txt = chapters_audio_dir / "_concat_chapters.txt"
        concat_txt.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in chapter_mp3s),
            encoding="utf-8",
        )
        subprocess.run(
            [ff_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(out_full)],
            capture_output=True,
            text=True,
            errors="ignore",
        )
        concat_txt.unlink(missing_ok=True)

        if ambient_preset and ambient_preset != "none":
            self._emit(cb, 0.59, f"🔥 Шаг 2/6: Наложение фонового эмбиента ({ambient_preset})...")
            mixer = AmbientMixer()
            amb_path = mixer.ensure_preset_exists(ambient_preset)
            if not (amb_path and amb_path.exists()):
                avail = [a for a in mixer.list_available_ambients() if a.get("exists") and a.get("path")]
                amb_path = Path(avail[0]["path"]) if avail else None
            if amb_path and amb_path.exists():
                master_audio = self.pm.audio_dir / "sleep_lore_master_audio.mp3"
                mixer.mix_voice_and_ambient(
                    voice_path=out_full,
                    ambient_path=amb_path,
                    output_path=master_audio,
                    ambient_volume=max(0.02, ambient_vol_pct / 100.0),
                    voice_volume=1.0,
                )
                return master_audio

        return out_full

    def _step_montage(
        self,
        final_audio: Path,
        visual_mode: str,
        slide_dur_sec: float,
        use_bw_film: bool,
        use_bfme2_frame: bool,
        use_sparks_overlay: bool,
        cb: Optional[Callable[[float, str], None]],
    ) -> Path:
        self._emit(cb, 0.62, "🎬 Шаг 3/6: Подготовка видеоряда и монтаж...")
        out_video = self.pm.project_dir / "final_sleep_lore_video.mp4"

        sparks_file = Path("assets/overlays/stardust_loop.mp4")
        sparks_arg = sparks_file if (use_sparks_overlay and sparks_file.exists()) else None

        bfme2_file = Path("assets/frames/bfme2_green_frame_loop.mp4")
        bg_arg = bfme2_file if (use_bfme2_frame and bfme2_file.exists()) else None

        def _m_cb(pct: float, msg: str):
            self._emit(cb, 0.64 + 0.22 * pct, f"🎬 Шаг 3/6: {msg}")

        if visual_mode == "ussr_library":
            ulib = USSRPhotoLibrary()
            if ulib.total_photos() == 0:
                raise ValueError("Библиотека ussr_photo_library/ пуста. Наполните её во вкладке 2.")
            ordered_paths = ulib.build_semantic_photo_sequence(
                chapters_dir=self.pm.chapters_dir,
                audio_chapters_dir=self.pm.audio_dir / "chapters",
                slide_duration_sec=float(slide_dur_sec),
                gemini_client=self.client,
                get_audio_dur_fn=self.editor.get_audio_duration,
            )
            self.editor.assemble_art_slideshow_timeline(
                arts_dir=self.pm.project_dir / "art_scenes",
                audio_path=final_audio,
                output_path=out_video,
                slide_duration_sec=float(slide_dur_sec),
                bg_image_path=bg_arg,
                sparks_overlay_path=sparks_arg,
                bw_film_style=use_bw_film,
                ordered_art_paths=ordered_paths,
                progress_callback=_m_cb,
            )
        elif visual_mode == "art_scenes":
            art_dir = self.pm.project_dir / "art_scenes"
            if not art_dir.exists() or not any(
                f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
                for f in art_dir.iterdir()
            ):
                raise ValueError("В папке art_scenes/ нет изображений для слайдшоу.")
            self.editor.assemble_art_slideshow_timeline(
                arts_dir=art_dir,
                audio_path=final_audio,
                output_path=out_video,
                slide_duration_sec=float(slide_dur_sec),
                bg_image_path=bg_arg,
                sparks_overlay_path=sparks_arg,
                bw_film_style=use_bw_film,
                progress_callback=_m_cb,
            )
        else:
            clips_map = {
                "clips_lotr": config.BASE_DIR / "clips_library" / "lotr",
                "clips_hp": config.BASE_DIR / "clips_library" / "harry_potter",
                "clips_sw": config.BASE_DIR / "clips_library" / "star_wars",
                "clips_project": self.pm.clips_dir,
            }
            clips_dir = clips_map.get(visual_mode, self.pm.clips_dir)
            if not clips_dir.exists() or not any(clips_dir.glob("*.mp4")):
                raise ValueError(f"В папке {clips_dir} нет видеоклипов (.mp4).")
            self.editor.assemble_sleep_lore_timeline(
                clips_dir=clips_dir,
                audio_path=final_audio,
                output_path=out_video,
                anti_content_id_frame=True,
                bg_image_path=bg_arg,
                max_clip_dur=3.5,
                sparks_overlay_path=sparks_arg,
                progress_callback=_m_cb,
            )
        return out_video

    def _compute_chapter_timings(self, outline: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        timings: List[Dict[str, str]] = []
        acc_sec = 0.0
        ch_aud_dir = self.pm.audio_dir / "chapters"
        for idx, ch in enumerate(outline):
            ch_num = int(ch.get("chapter_number", idx + 1))
            mp3_p = ch_aud_dir / f"chapter_{ch_num:02d}.mp3"
            if not mp3_p.exists():
                continue
            mins = int(acc_sec // 60)
            secs = int(acc_sec % 60)
            hrs = mins // 60
            mins_rem = mins % 60
            t_str = f"{hrs}:{mins_rem:02d}:{secs:02d}" if hrs > 0 else f"{mins_rem:02d}:{secs:02d}"
            timings.append({"time": t_str, "title": ch.get("title", f"Глава {ch_num}")})
            acc_sec += self.editor.get_audio_duration(mp3_p)
        return timings

    def _step_cover_and_seo(
        self,
        subject: str,
        outline: List[Dict[str, Any]],
        visual_mode: str,
        lang: str,
        cb: Optional[Callable[[float, str], None]],
    ) -> Dict[str, Any]:
        self._emit(cb, 0.88, f"🎨 Шаг 4/6 ({lang.upper()}): Генерация YouTube SEO и обложки...")
        ctx = self._collect_context(subject, outline)
        concepts = self.lore_gen.suggest_cover_concepts(ctx, lang=lang)
        (self.pm.project_dir / "cover_concepts.json").write_text(
            json.dumps(concepts, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        timings = self._compute_chapter_timings(outline)
        seo = self.lore_gen.generate_youtube_seo(ctx, chapter_timings=timings or None, lang=lang)
        (self.pm.project_dir / "youtube_seo.json").write_text(
            json.dumps(seo, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (self.pm.project_dir / "youtube_seo.txt").write_text(
            f"ЗАГОЛОВОК:\n{seo.get('title', '')}\n\nОПИСАНИЕ:\n{seo.get('description', '')}\n\nТЕГИ:\n{seo.get('tags', '')}\n",
            encoding="utf-8",
        )

        cover_out = self.pm.thumbnails_dir / "autopilot_cover.jpg"
        cover_created = False

        if visual_mode == "ussr_library":
            ulib = USSRPhotoLibrary()
            for cat in ("smersh_war", "stalin", "moscow_ussr", "soviet_people", "germany_ww2", "lenin"):
                files = ulib.get_category_files(cat)
                if files:
                    s2 = concepts.get("style2", {})
                    def_badge = "ARCHIVO SECRETO" if lang == "es" else "СЕКРЕТНЫЙ АРХИВ"
                    def_h1 = "HISTORIA OCULTA" if lang == "es" else "ТАЙНАЯ ИСТОРИЯ"
                    def_h2 = "DE LA URSS" if lang == "es" else "СССР"
                    create_ussr_doc_thumb(
                        image_path=str(files[0]),
                        output_image_path=str(cover_out),
                        yellow_text=str(s2.get("line1", def_h1)).strip().upper(),
                        white_text=str(s2.get("line2", def_h2)).strip().upper(),
                        red_banner=str(concepts.get("style3", {}).get("top_text", def_badge)).strip().upper(),
                        arrow_mode="arrow",
                    )
                    cover_created = True
                    break

        if not cover_created:
            art_dir = self.pm.project_dir / "art_scenes"
            src_dir = self.pm.thumbnails_dir / "sources"
            pool: List[Path] = []
            for d in (src_dir, art_dir):
                if d.exists():
                    pool.extend(
                        sorted(f for f in d.iterdir() if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
                    )
            if len(pool) >= 2:
                s1 = concepts.get("style1", {})
                create_sleep_lore_thumb_1_dual(
                    left_img_path=str(pool[0]),
                    right_img_path=str(pool[1]),
                    output_image_path=str(cover_out),
                    top_word=s1.get("top", "LORE" if lang == "es" else "ЛОР"),
                    mid_word=s1.get("mid", "para" if lang == "es" else "для"),
                    bot_word=s1.get("bot", "DORMIR" if lang == "es" else "СНА"),
                )
                cover_created = True
            elif len(pool) == 1:
                create_sleep_lore_thumb_3_hero(
                    input_image_path=str(pool[0]),
                    output_image_path=str(cover_out),
                    top_text=concepts.get("style3", {}).get("top_text", "HISTORIA NOCTURNA" if lang == "es" else "ИСТОРИЯ НА НОЧЬ"),
                )
                cover_created = True

        return {
            "seo": seo,
            "concepts": concepts,
            "cover_path": str(cover_out) if cover_created and cover_out.exists() else None,
        }

    def _step_shorts(
        self,
        subject: str,
        outline: List[Dict[str, Any]],
        visual_mode: str,
        voice_id: str,
        ambient_preset: str,
        lang: str,
        cb: Optional[Callable[[float, str], None]],
    ) -> Optional[str]:
        self._emit(cb, 0.92, f"📱 Шаг 5/6 ({lang.upper()}): Создание Shorts-тизера...")
        clips_map = {
            "clips_lotr": config.BASE_DIR / "clips_library" / "lotr",
            "clips_hp": config.BASE_DIR / "clips_library" / "harry_potter",
            "clips_sw": config.BASE_DIR / "clips_library" / "star_wars",
        }
        sh_clips_dir = clips_map.get(visual_mode, self.pm.clips_dir)
        if not sh_clips_dir.exists() or not any(sh_clips_dir.glob("*.mp4")):
            # Если в текущем проекте нет mp4-шотов, пробуем любую непустую библиотеку клипов
            for cand in (
                config.BASE_DIR / "clips_library" / "lotr",
                config.BASE_DIR / "clips_library" / "harry_potter",
                config.BASE_DIR / "clips_library" / "star_wars",
            ):
                if cand.exists() and any(cand.glob("*.mp4")):
                    sh_clips_dir = cand
                    break
            else:
                return None

        ctx = self._collect_context(subject, outline)
        s_data = self.lore_gen.generate_shorts_teaser(ctx, lang=lang)
        (self.pm.project_dir / "shorts_teaser.json").write_text(
            json.dumps(s_data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        sh_text = s_data.get("script_text", "").strip()
        if not sh_text:
            return None

        sh_voice_wav = self.pm.audio_dir / "shorts_voice.wav"
        sh_voice_wav.parent.mkdir(parents=True, exist_ok=True)
        vs_client = VoiceStudioClient()
        if vs_client.is_running():
            vs_client.synthesize_to_file(
                sh_text,
                sh_voice_wav,
                voice_sample_name=voice_id,
                language=lang,
                speed=0.98,
                num_step=16,
                denoise=False,
                resume_cache=False,
            )
        else:
            edge_voice = "es-ES-AlvaroNeural" if lang == "es" else "ru-RU-DmitryNeural"
            TTSSynthesizer(voice=edge_voice, rate="-5%").synthesize_to_file(sh_text, sh_voice_wav)

        final_sh_audio = sh_voice_wav
        if ambient_preset and ambient_preset != "none":
            mix = AmbientMixer()
            amb_p = mix.ensure_preset_exists(ambient_preset)
            if amb_p and amb_p.exists():
                sh_master = self.pm.audio_dir / "shorts_master.mp3"
                mix.mix_voice_and_ambient(sh_voice_wav, amb_p, sh_master, ambient_volume=0.10, voice_volume=1.0)
                final_sh_audio = sh_master

        sh_out_mp4 = self.pm.project_dir / "sleep_lore_shorts.mp4"
        def_top = "¿NO PUEDES DORMIR?" if lang == "es" else "НЕ МОЖЕШЬ УСНУТЬ?"
        def_bot = "HISTORIA COMPLETA EN EL CANAL ↓" if lang == "es" else "ПОЛНАЯ ИСТОРИЯ НА КАНАЛЕ ↓"
        self.editor.assemble_sleep_shorts(
            clips_dir=sh_clips_dir,
            audio_path=final_sh_audio,
            output_path=sh_out_mp4,
            top_caption=s_data.get("top_caption", def_top),
            bottom_cta=s_data.get("bottom_cta", def_bot),
            script_text=sh_text,
            progress_callback=lambda p, m: self._emit(cb, 0.94 + 0.05 * p, f"📱 Шаг 5/6: {m}"),
        )
        return str(sh_out_mp4) if sh_out_mp4.exists() else None

    def run(
        self,
        subject: str,
        num_chapters: int = 8,
        visual_mode: str = "ussr_library",
        slide_dur_sec: float = 16.0,
        voice_id: str = "narrator_whisper_baritone",
        vs_speed: float = 0.98,
        vs_steps: int = 20,
        vs_denoise: bool = False,
        ambient_preset: str = "campfire",
        ambient_vol_pct: int = 10,
        use_bw_film: bool = False,
        use_bfme2_frame: bool = False,
        use_sparks_overlay: bool = True,
        generate_shorts: bool = True,
        resume_existing: bool = True,
        lang: str = "ru",
        progress_callback: Optional[Callable[[float, str], None]] = None,
    ) -> Dict[str, Any]:
        """Запускает полный цикл создания видео Sleep Lore / СССР-документалки (ru или es)."""
        outline = self._step_script(subject, num_chapters, resume_existing, lang, progress_callback)
        final_audio = self._step_voice_and_ambient(
            voice_id=voice_id,
            vs_speed=vs_speed,
            vs_steps=vs_steps,
            vs_denoise=vs_denoise,
            ambient_preset=ambient_preset,
            ambient_vol_pct=ambient_vol_pct,
            resume_existing=resume_existing,
            lang=lang,
            cb=progress_callback,
        )
        video_path = self._step_montage(
            final_audio=final_audio,
            visual_mode=visual_mode,
            slide_dur_sec=slide_dur_sec,
            use_bw_film=use_bw_film,
            use_bfme2_frame=use_bfme2_frame,
            use_sparks_overlay=use_sparks_overlay,
            cb=progress_callback,
        )
        pack = self._step_cover_and_seo(subject, outline, visual_mode, lang, progress_callback)
        shorts_path = None
        if generate_shorts:
            shorts_path = self._step_shorts(subject, outline, visual_mode, voice_id, ambient_preset, lang, progress_callback)

        self._emit(progress_callback, 1.0, f"✅ Автопилот ({lang.upper()}) завершил все этапы!")
        return {
            "lang": lang,
            "video_path": str(video_path),
            "audio_path": str(final_audio),
            "cover_path": pack.get("cover_path"),
            "shorts_path": shorts_path,
            "seo": pack.get("seo", {}),
            "chapters_count": len(outline),
        }
