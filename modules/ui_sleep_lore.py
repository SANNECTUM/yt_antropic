import os
import re
import json
import random
from pathlib import Path
from typing import Optional, List, Dict, Any
import streamlit as st
import config
from modules.project_manager import ProjectManager
from modules.llm_client import GeminiClient
from modules.lore_script_generator import LoreScriptGenerator
from modules.scene_chopper import SceneChopper
from modules.tts_synthesizer import TTSSynthesizer
from modules.ambient_mixer import AmbientMixer
from modules.video_editor import VideoEditor


def render_sleep_lore_interface(pm: ProjectManager, model_name: str):
    """
    Выделенный интерфейс для создания длинных усыпляющих видео (1-3 часа):
    'Засыпай под полную историю Средиземья / Первая эпоха / Сильмариллион'.
    """
    st.markdown("## 🌙 Длинные истории на ночь (Sleep Lore • 1–3 часа)")
    st.caption("Глубокий мифологический эпос (Google Gemini) • Нарезка фильмов (Scene Chopper) • Усыпляющая озвучка + Эмбиент костра • Защита от YouTube Content ID")

    # Создаем 8 основных вкладок (0 — Автопилот + 1..7 по шагам)
    tab_autopilot, tab_script, tab_chopper, tab_tts, tab_montage, tab_thumbs, tab_shorts, tab_files = st.tabs([
        "🚀 0. Автопилот (1 клик)",
        "📜 1. Сценарий эпоса (1–2 часа)",
        "🎬 2. Нарезка фильмов (Scene Chopper)",
        "🎙️ 3. Озвучка & Эмбиент костра",
        "🎞️ 4. Сборка видео (Анти-Content ID)",
        "🖼️ 5. Обложки (Лор для сна)",
        "📱 6. Shorts-тизер (9:16)",
        "📂 7. Файлы проекта"
    ])

    # =========================================================================
    # ВКЛАДКА 0: АВТОПИЛОТ ПОД КЛЮЧ
    # =========================================================================
    with tab_autopilot:
        st.subheader("🚀 0. Автопилот: создание видео под ключ в 1 клик")
        st.caption("Полный цикл без остановок: План и 12 глав сценария → Подбор фото/арта по смыслу → Озвучка (VoiceStudio) + Эмбиент → Монтаж → Обложка + YouTube SEO → Shorts-тизер.")

        import importlib
        import modules.voicestudio_client
        import modules.sleep_lore_autopilot
        importlib.reload(modules.voicestudio_client)
        importlib.reload(modules.sleep_lore_autopilot)
        from modules.voicestudio_client import VoiceStudioClient
        from modules.sleep_lore_autopilot import SleepLoreAutopilotRunner

        c_ap1, c_ap2 = st.columns([2, 1])
        with c_ap1:
            ap_preset_keys = list(LoreScriptGenerator.PRESETS.keys())
            ap_preset_labels = [
                f"{LoreScriptGenerator.PRESETS[k]['title']} — {LoreScriptGenerator.PRESETS[k]['description'][:45]}..."
                for k in ap_preset_keys
            ]
            ap_chosen_idx = st.selectbox(
                "Вселенная / Пресет истории:",
                range(len(ap_preset_keys)),
                format_func=lambda i: ap_preset_labels[i],
                key="ap_lore_preset_select"
            )
            ap_preset_key = ap_preset_keys[ap_chosen_idx]
            ap_preset = LoreScriptGenerator.PRESETS[ap_preset_key]
        with c_ap2:
            ap_num_chapters = st.slider("Количество глав:", min_value=4, max_value=12, value=8, key="ap_num_chapters")

        ap_def_subj = ap_preset["prompt_subject"] or "Напишите тему, вселенную или эпоху..."
        if st.session_state.get("_last_ap_preset") != ap_preset_key:
            st.session_state["ap_subject_input"] = ap_def_subj
            st.session_state["_last_ap_preset"] = ap_preset_key

        ap_subject = st.text_area("Тема и ключевые события:", height=95, key="ap_subject_input")

        c_vis, c_aud = st.columns(2)
        with c_vis:
            st.markdown("#### 🎞️ Видеоряд")
            ap_vis_options = [
                ("ussr_library", "🗂️ Тематическая библиотека СССР (ussr_photo_library/)"),
                ("clips_lotr", "💍 Клипы: Властелин Колец (clips_library/lotr/)"),
                ("clips_hp", "⚡ Клипы: Гарри Поттер (clips_library/harry_potter/)"),
                ("clips_sw", "🌌 Клипы: Звёздные Войны (clips_library/star_wars/)"),
                ("clips_project", "📂 Клипы текущего проекта (clips/)"),
            ]
            def_vis_idx = 0
            if ap_preset_key.startswith("hp_"):
                def_vis_idx = 2
            elif ap_preset_key.startswith("sw_"):
                def_vis_idx = 3
            elif not ap_preset_key.startswith("ussr_"):
                def_vis_idx = 1
            ap_vis_idx = st.selectbox(
                "Источник видеоряда:",
                range(len(ap_vis_options)),
                format_func=lambda i: ap_vis_options[i][1],
                index=def_vis_idx,
                key="ap_vis_mode_sel"
            )
            ap_vis_mode = ap_vis_options[ap_vis_idx][0]
            ap_slide_dur = st.slider("Длительность слайда (сек):", min_value=10, max_value=30, value=16, step=2, key="ap_slide_dur")
            ap_bw_film = st.checkbox("🎞️ Чёрно-белый советский кинофильтр", value=ap_preset_key.startswith("ussr_"), key="ap_bw_film")
            ap_bfme2_frame = st.checkbox("💍 Зелёная рамка BFME2 с крутящимся Кольцом", value=False, key="ap_bfme2_frame")
            ap_sparks = st.checkbox("✨ Золотые искры (Звёздная пыль)", value=True, key="ap_sparks")

        with c_aud:
            st.markdown("#### 🎙️ Озвучка и эмбиент")
            ap_vs = VoiceStudioClient()
            ap_vs_on = ap_vs.is_running()
            ap_voice_id = "narrator_whisper_baritone"
            if ap_vs_on:
                st.success("🟢 VoiceStudio активен (`:3900`)")
                ap_voices = ap_vs.list_available_voices()
                if ap_voices:
                    def_vi = 0
                    for vi_idx, vi_item in enumerate(ap_voices):
                        if "whisper" in vi_item["name"].lower() or "narrator_calm" in vi_item["name"].lower():
                            def_vi = vi_idx
                            break
                    chosen_vi = st.selectbox(
                        "Голос VoiceStudio:",
                        range(len(ap_voices)),
                        index=def_vi,
                        format_func=lambda i: f"🎙️ {ap_voices[i]['title']}",
                        key="ap_vs_voice_sel"
                    )
                    ap_voice_id = ap_voices[chosen_vi]["id"]
            else:
                st.warning("🟡 VoiceStudio не запущен — при старте будет использован резервный Edge-TTS (`ru-RU-DmitryNeural`).")

            ap_vs_speed = st.slider("Темп речи:", min_value=0.85, max_value=1.08, value=0.98, step=0.01, key="ap_vs_speed")
            ap_vs_steps = st.select_slider("Качество / скорость (steps):", options=[12, 16, 20, 24], value=20, key="ap_vs_steps")

            ap_mixer = AmbientMixer()
            ap_ambs = ap_mixer.list_available_ambients()
            ap_amb_choices = [("none", "🔇 Без фоновой мелодии")] + [(a["id"], f"🎵 {a['name']}") for a in ap_ambs]
            ap_amb_idx = st.selectbox(
                "Фоновый эмбиент:",
                range(len(ap_amb_choices)),
                index=1 if len(ap_amb_choices) > 1 else 0,
                format_func=lambda i: ap_amb_choices[i][1],
                key="ap_amb_sel"
            )
            ap_amb_preset = ap_amb_choices[ap_amb_idx][0]
            ap_amb_vol = st.slider("Громкость фона (%):", min_value=4, max_value=60, value=28, step=1, key="ap_amb_vol")

        c_opt1, c_opt2, c_opt3 = st.columns(3)
        with c_opt1:
            ap_lang_choice = st.selectbox(
                "🌍 Язык видео:",
                [
                    ("ru", "🇷🇺 Русский (ru)"),
                    ("es", "🇪🇸 Испанский (es)"),
                    ("both", "🌍 Оба языка подряд (RU + ES)"),
                ],
                format_func=lambda x: x[1],
                key="ap_lang_sel"
            )[0]
        with c_opt2:
            ap_gen_shorts = st.checkbox("📱 Также собрать Shorts-тизер (9:16)", value=True, key="ap_gen_shorts")
        with c_opt3:
            ap_resume = st.checkbox("♻️ Продолжать с уже готовых глав и аудио", value=False, key="ap_resume_existing")

        if st.button("🚀 ЗАПУСТИТЬ АВТОПИЛОТ ПОД КЛЮЧ", type="primary", use_container_width=True, key="btn_run_sleep_autopilot"):
            if not ap_subject.strip() or ap_subject.strip().startswith("Напишите тему"):
                st.error("Укажите тему истории перед запуском автопилота.")
            else:
                ap_prog = st.progress(0.0)
                ap_stat = st.empty()
                try:
                    langs_to_run = ["ru", "es"] if ap_lang_choice == "both" else [ap_lang_choice]
                    all_results = []
                    for l_idx, cur_lang in enumerate(langs_to_run):
                        target_pm = pm
                        if ap_lang_choice == "both" and cur_lang == "es":
                            target_pm = ProjectManager(f"{pm.project_dir.name}_es")
                            # Если используются art_scenes, копируем их в _es проект при отсутствии
                            src_arts = pm.project_dir / "art_scenes"
                            dst_arts = target_pm.project_dir / "art_scenes"
                            if src_arts.exists() and not any(dst_arts.glob("*.*")):
                                import shutil
                                dst_arts.mkdir(parents=True, exist_ok=True)
                                for f_art in src_arts.iterdir():
                                    if f_art.is_file():
                                        shutil.copy2(f_art, dst_arts / f_art.name)

                        base_f = l_idx / len(langs_to_run)
                        span_f = 1.0 / len(langs_to_run)
                        runner = SleepLoreAutopilotRunner(target_pm, model_name=model_name)
                        res = runner.run(
                            subject=ap_subject.strip(),
                            num_chapters=ap_num_chapters,
                            visual_mode=ap_vis_mode,
                            slide_dur_sec=float(ap_slide_dur),
                            voice_id=ap_voice_id,
                            vs_speed=ap_vs_speed,
                            vs_steps=ap_vs_steps,
                            vs_denoise=False,
                            ambient_preset=ap_amb_preset,
                            ambient_vol_pct=ap_amb_vol,
                            use_bw_film=ap_bw_film,
                            use_bfme2_frame=ap_bfme2_frame,
                            use_sparks_overlay=ap_sparks,
                            generate_shorts=ap_gen_shorts,
                            resume_existing=ap_resume,
                            lang=cur_lang,
                            progress_callback=lambda p, m, b=base_f, s=span_f: (ap_prog.progress(b + s * p), ap_stat.text(m)),
                        )
                        all_results.append(res)
                    st.session_state["ap_last_result"] = all_results[-1]
                    st.session_state["ap_all_results"] = all_results
                    st.success("🎉 Автопилот успешно завершил создание видео, обложки и SEO!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Ошибка автопилота: {e}")

        ap_results_list = st.session_state.get("ap_all_results") or (
            [st.session_state["ap_last_result"]] if st.session_state.get("ap_last_result") else []
        )
        for res_idx, ap_res in enumerate(ap_results_list):
            st.divider()
            lang_badge = (ap_res.get("lang") or "ru").upper()
            st.markdown(f"### ✅ Результаты запуска автопилота ({lang_badge})")
            if ap_res.get("cover_path") and Path(ap_res["cover_path"]).exists():
                st.image(ap_res["cover_path"], caption=f"Готовая обложка ({lang_badge}, 1280×720)", width=480)
            if ap_res.get("video_path") and Path(ap_res["video_path"]).exists():
                st.video(ap_res["video_path"])
            if ap_res.get("shorts_path") and Path(ap_res["shorts_path"]).exists():
                st.markdown(f"#### 📱 Готовый Shorts-тизер ({lang_badge})")
                st.video(ap_res["shorts_path"])
            seo_res = ap_res.get("seo") or {}
            if seo_res:
                st.text_input(f"YouTube Заголовок ({lang_badge}):", value=seo_res.get("title", ""), key=f"ap_seo_t_{res_idx}")
                st.text_area(f"YouTube Описание ({lang_badge}):", value=seo_res.get("description", ""), height=160, key=f"ap_seo_d_{res_idx}")
                st.text_input(f"YouTube Теги ({lang_badge}):", value=seo_res.get("tags", ""), key=f"ap_seo_tags_{res_idx}")

    # =========================================================================
    # ВКЛАДКА 1: СЦЕНАРИЙ ЭПОСА
    # =========================================================================
    with tab_script:
        st.subheader("📜 1. Генерация масштабного усыпляющего эпоса")
        st.caption("Создание плавного, медитативного повествования по главам. Каждая глава пишется глубоким литературным языком без резких фраз и кликбейта.")

        c_preset, c_ch_count = st.columns([2, 1])
        with c_preset:
            preset_keys = list(LoreScriptGenerator.PRESETS.keys())
            preset_labels = [
                f"{LoreScriptGenerator.PRESETS[k]['title']} — {LoreScriptGenerator.PRESETS[k]['description'][:45]}..."
                for k in preset_keys
            ]
            chosen_idx = st.selectbox(
                "Вселенная / Пресет истории:",
                range(len(preset_keys)),
                format_func=lambda i: preset_labels[i],
                key="lore_preset_select"
            )
            selected_preset_key = preset_keys[chosen_idx]
            selected_preset = LoreScriptGenerator.PRESETS[selected_preset_key]

        with c_ch_count:
            num_chapters = st.slider("Количество глав:", min_value=4, max_value=12, value=8, help="8 глав по ~1800 слов дают примерно 1 час 45 минут непрерывного дикторского чтения.")

        # Поле темы: при переключении пресета принудительно обновляем текст в session_state
        default_subject = selected_preset["prompt_subject"] or "Напишите тему, вселенную или эпоху..."
        if st.session_state.get("_last_lore_preset") != selected_preset_key:
            st.session_state["lore_subject_input"] = default_subject
            st.session_state["_last_lore_preset"] = selected_preset_key

        user_subject = st.text_area(
            "Тема и ключевые события эпоса:",
            height=110,
            key="lore_subject_input"
        )

        st.divider()
        st.markdown("### 📋 Шаг 1: План глав (Outline)")

        outline_file = pm.project_dir / "lore_outline.json"
        saved_outline = []
        if outline_file.exists():
            try:
                saved_outline = json.loads(outline_file.read_text(encoding="utf-8"))
            except Exception:
                saved_outline = []

        c_btn_plan, c_status_plan = st.columns([1, 2])
        with c_btn_plan:
            if st.button("✨ Составить план глав", type="primary", use_container_width=True):
                with st.spinner("Создание структуры великого эпоса через Gemini..."):
                    try:
                        import importlib
                        import modules.lore_script_generator
                        importlib.reload(modules.lore_script_generator)
                        client = GeminiClient(model_name=model_name)
                        lore_gen = modules.lore_script_generator.LoreScriptGenerator(client)
                        outline = lore_gen.generate_outline(user_subject, num_chapters=num_chapters)
                        outline_file.write_text(json.dumps(outline, ensure_ascii=False, indent=2), encoding="utf-8")
                        saved_outline = outline
                        st.success(f"План из {len(outline)} глав готов!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Ошибка составления плана: {e}")

        if saved_outline:
            st.info(f"Текущий план содержит **{len(saved_outline)} глав**:")
            for idx, ch in enumerate(saved_outline):
                with st.expander(f"Глава {ch.get('chapter_number', idx+1)}: {ch.get('title', '')}"):
                    st.write(ch.get("summary", ""))

            st.divider()
            st.markdown("### ✍️ Шаг 2: Поглавная генерация полного текста")
            st.caption("Генерируйте главы по очереди или все сразу. Каждая глава сохраняется в папку `chapters/`.")

            chapters_dir = pm.chapters_dir
            existing_chapters = sorted(chapters_dir.glob("chapter_*.txt"))
            total_words = 0
            for f in existing_chapters:
                total_words += len(f.read_text(encoding="utf-8").split())

            est_minutes = int(total_words / 130) if total_words > 0 else 0
            st.metric(
                label="Готовый объем текста",
                value=f"{total_words:,} слов",
                delta=f"~{est_minutes // 60} ч {est_minutes % 60} мин усыпляющего голоса"
            )

            col_all_gen, col_all_opt = st.columns([1, 2])
            with col_all_opt:
                use_human_pro = st.checkbox(
                    "🧠 Живой авторский стиль (факты из Wiki + проход редактора против ИИ-штампов)",
                    value=True,
                    key="lore_human_pro_style",
                    help="Подтягивает реальные детали с Fandom Wiki и прогоняет каждую главу через редактора, убирая шаблонные ИИ-фразы."
                )

            def _get_chapter_wiki_ctx(ch_title_str: str) -> str:
                if not use_human_pro:
                    return ""
                try:
                    import importlib
                    import modules.wiki_art_fetcher
                    importlib.reload(modules.wiki_art_fetcher)
                    uni = "harry_potter" if (
                        selected_preset_key.startswith("hp_")
                        or any(w in (user_subject + " " + pm.project_dir.name).lower() for w in ["поттер", "хогвартс", "дамблдор", "снегг", "азкабан", "слизерин", "волан", "hp_"])
                    ) else "lotr"
                    # Берём ключевые слова из названия главы и темы
                    raw_topics = [t.strip() for t in re.split(r"[,:;—–\-\(\)]", ch_title_str) if len(t.strip()) >= 4][:3]
                    if not raw_topics:
                        raw_topics = [user_subject[:60]]
                    return modules.wiki_art_fetcher.WikiArtFetcher().fetch_lore_summary(raw_topics, universe=uni)
                except Exception:
                    return ""

            with col_all_gen:
                if st.button("⚡ Сгенерировать все главы по очереди", use_container_width=True):
                    try:
                        import importlib
                        import modules.lore_script_generator
                        importlib.reload(modules.lore_script_generator)
                        client = GeminiClient(model_name=model_name)
                        lore_gen = modules.lore_script_generator.LoreScriptGenerator(client)
                        prog_bar = st.progress(0.0)
                        status_text = st.empty()

                        prev_summary = ""
                        for c_idx, ch_info in enumerate(saved_outline):
                            ch_num = ch_info.get("chapter_number", c_idx + 1)
                            ch_file = chapters_dir / f"chapter_{ch_num:02d}.txt"

                            status_text.text(f"Написание Главы {ch_num}/{len(saved_outline)}: {ch_info.get('title', '')}...")
                            prog_bar.progress(c_idx / len(saved_outline))

                            wiki_ctx = _get_chapter_wiki_ctx(ch_info.get("title", ""))
                            ch_text = lore_gen.generate_chapter_content(
                                subject=user_subject,
                                chapter_info=ch_info,
                                full_outline=saved_outline,
                                previous_chapter_summary=prev_summary,
                                target_words=1800,
                                wiki_lore_context=wiki_ctx,
                                human_polish=use_human_pro,
                            )
                            ch_file.write_text(ch_text, encoding="utf-8")
                            prev_summary = ch_info.get("summary", "")

                        prog_bar.progress(1.0)
                        status_text.text("Все главы успешно написаны!")
                        st.success("Все главы сгенерированы и сохранены!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Ошибка при генерации глав: {e}")

            # Просмотр и редактирование отдельных глав
            st.markdown("#### Главы по отдельности:")
            for c_idx, ch_info in enumerate(saved_outline):
                ch_num = ch_info.get("chapter_number", c_idx + 1)
                ch_file = chapters_dir / f"chapter_{ch_num:02d}.txt"
                has_content = ch_file.exists()
                c_head, c_act = st.columns([3, 1])

                with c_head:
                    icon = "🟢" if has_content else "⚪"
                    words_in_ch = len(ch_file.read_text(encoding="utf-8").split()) if has_content else 0
                    st.markdown(f"**{icon} Глава {ch_num}: {ch_info.get('title', '')}** ({words_in_ch} слов)")

                with c_act:
                    if st.button(f"Генерировать #{ch_num}", key=f"btn_gen_ch_{ch_num}"):
                        with st.spinner(f"Пишем главу {ch_num}..."):
                            import importlib
                            import modules.lore_script_generator
                            importlib.reload(modules.lore_script_generator)
                            client = GeminiClient(model_name=model_name)
                            lore_gen = modules.lore_script_generator.LoreScriptGenerator(client)
                            wiki_ctx = _get_chapter_wiki_ctx(ch_info.get("title", ""))
                            ch_text = lore_gen.generate_chapter_content(
                                subject=user_subject,
                                chapter_info=ch_info,
                                full_outline=saved_outline,
                                previous_chapter_summary=None,
                                target_words=1800,
                                wiki_lore_context=wiki_ctx,
                                human_polish=use_human_pro,
                            )
                            ch_file.write_text(ch_text, encoding="utf-8")
                            st.success(f"Глава {ch_num} сохранена!")
                            st.rerun()

                if has_content:
                    with st.expander(f"Просмотр текста главы #{ch_num}"):
                        ch_mtime = int(ch_file.stat().st_mtime)
                        edited_ch = st.text_area(
                            f"Текст главы {ch_num}",
                            value=ch_file.read_text(encoding="utf-8"),
                            height=250,
                            key=f"ch_text_area_{pm.project_dir.name}_{ch_num}_{ch_mtime}"
                        )
                        if st.button(f"Сохранить изменения #{ch_num}", key=f"btn_save_ch_{ch_num}"):
                            ch_file.write_text(edited_ch, encoding="utf-8")
                            st.success("Сохранено!")
                            st.rerun()

            # Склейка в единый сценарий
            st.divider()
            if existing_chapters:
                if st.button("💾 Объединить все главы в общий сценарий проекта (`script.md`)", use_container_width=True):
                    full_text = []
                    for f in existing_chapters:
                        full_text.append(f.read_text(encoding="utf-8"))
                    merged = "\n\n".join(full_text)
                    pm.save_script(merged)
                    st.success(f"Общий сценарий ({len(merged.split())} слов) сохранен в `script.md`!")

    # =========================================================================
    # ВКЛАДКА 2: НАРЕЗКА ФИЛЬМОВ (SCENE CHOPPER)
    # =========================================================================
    with tab_chopper:
        st.subheader("🎬 2. Нарезка фильмов (Scene Chopper) & Библиотека сцен")
        st.caption("Положите скачанные фильмы в папку нужной вселенной (`movies/lotr/` или `movies/harry_potter/`), либо укажите свой файл ниже. Нарезанные шоты автоматически сохранятся в отдельную папку отрывков.")

        chop_universe = st.radio(
            "Вселенная / папка для нарезки и хранения отрывков:",
            [
                "💍 Властелин Колец (movies/lotr → clips_library/lotr)",
                "⚡ Гарри Поттер (movies/harry_potter → clips_library/harry_potter)",
                "🌌 Звёздные Войны (movies/star_wars → clips_library/star_wars)",
                "📂 Текущий проект (movies → clips/ проекта)",
            ],
            index=0,
            horizontal=False,
            key="chopper_universe_select"
        )
        if chop_universe.startswith("💍"):
            movies_folder = config.MOVIES_DIR / "lotr"
            target_clips_dir = config.BASE_DIR / "clips_library" / "lotr"
        elif chop_universe.startswith("⚡"):
            movies_folder = config.MOVIES_DIR / "harry_potter"
            target_clips_dir = config.BASE_DIR / "clips_library" / "harry_potter"
        elif chop_universe.startswith("🌌"):
            movies_folder = config.MOVIES_DIR / "star_wars"
            target_clips_dir = config.BASE_DIR / "clips_library" / "star_wars"
        else:
            movies_folder = config.MOVIES_DIR
            target_clips_dir = pm.clips_dir

        movies_folder.mkdir(parents=True, exist_ok=True)
        target_clips_dir.mkdir(parents=True, exist_ok=True)
        detected_in_default = SceneChopper.find_movies_in_dir(movies_folder)

        st.info(
            f"📂 **Папка исходных фильмов:** `{movies_folder}`\n\n"
            f"🎞️ **Папка готовых отрывков:** `{target_clips_dir}`"
        )

        source_mode = st.radio(
            "Откуда брать фильмы:",
            [
                f"📂 Из папки movies/ в проекте (найдено файлов: {len(detected_in_default)})",
                "💻 Указать путь к своей папке с фильмами или к конкретному файлу"
            ],
            index=0 if detected_in_default else 1,
            key="chopper_source_mode"
        )

        target_movie_files: List[Path] = []
        if source_mode.startswith("📂"):
            if detected_in_default:
                selected_names = st.multiselect(
                    "Выберите фильмы для пакетной нарезки:",
                    [m.name for m in detected_in_default],
                    default=[m.name for m in detected_in_default],
                    key="chopper_multiselect_movies"
                )
                target_movie_files = [m for m in detected_in_default if m.name in selected_names]
            else:
                st.warning(f"Папка `{movies_folder}` пока пуста. Переместите туда скачанные фильмы и нажмите `R` (обновить страницу), либо укажите путь к ним вручную ниже.")
        else:
            movie_path_str = st.text_input(
                "Путь к папке со скачанными фильмами ИЛИ к одному видеофайлу (можно прямо с кавычками через «Копировать как путь»):",
                placeholder="например: C:\\Users\\berze\\Downloads\\LOTR  или  D:\\Movies\\Fellowship.mkv",
                key="chopper_movie_path_input"
            )
            if movie_path_str.strip():
                p_clean = SceneChopper.clean_user_path(movie_path_str)
                if p_clean.exists() and p_clean.is_dir():
                    target_movie_files = SceneChopper.find_movies_in_dir(p_clean)
                    st.success(f"Найдено фильмов в папке: **{len(target_movie_files)}** ({', '.join(m.name for m in target_movie_files[:5])})")
                elif p_clean.exists() and p_clean.is_file():
                    target_movie_files = [p_clean]
                    st.success(f"Выбран файл: `{p_clean.name}` ({p_clean.stat().st_size / (1024**3):.2f} ГБ)")
                else:
                    st.error(f"Путь не найден: `{p_clean}`")

        c_chop1, c_chop2, c_chop3 = st.columns(3)
        with c_chop1:
            cat_keys = list(SceneChopper.CATEGORIES.keys())
            chosen_cat = st.selectbox(
                "Категория шотов:",
                cat_keys,
                format_func=lambda k: f"{k} ({SceneChopper.CATEGORIES[k][:28]}...)",
                key="chopper_category_select"
            )
        with c_chop2:
            max_clips_to_cut = st.slider(
                "Шотов с КАЖДОГО файла:",
                min_value=15,
                max_value=500,
                value=50,
                step=5,
                help="Для 1 фильма достаточно 50–80 шотов. Для длинного файла со всеми 8 частями сразу (18 часов) ставьте 350–450 шотов!"
            )
        with c_chop3:
            anti_cid = st.checkbox("Защита Content ID (Slow-mo 0.85x, Зум 1.05x, Dark grade)", value=True)
            crop_tr_watermark = st.checkbox(
                "✂️ Срезать водяной знак сверху справа",
                value=chop_universe.startswith("⚡"),
                help="Смещает кроп к левому нижнему краю, физически вырезая логотип/водяной знак из правого верхнего угла без мыла.",
                key="chopper_crop_tr_watermark"
            )
            skip_start_min = st.number_input(
                "Пропустить начало файла (мин):",
                min_value=0,
                max_value=60,
                value=0,
                step=1,
                help="Если в начале файла есть лишний мультик/заставка — укажите сколько минут пропустить (например, 10).",
                key="chopper_skip_start_min"
            )

        btn_label = (
            f"🚀 Нарезать выбранные фильмы ({len(target_movie_files)} шт. × {max_clips_to_cut} шотов)"
            if len(target_movie_files) > 1
            else "🚀 Нарезать фильм на кадры"
        )

        if st.button(btn_label, type="primary", use_container_width=True):
            if not target_movie_files:
                st.error("Сначала положите фильмы в папку `movies/` или укажите верный путь к папке/файлу.")
            else:
                import importlib
                import modules.scene_chopper
                importlib.reload(modules.scene_chopper)
                chopper = modules.scene_chopper.SceneChopper()
                prog_bar = st.progress(0.0)
                stat_label = st.empty()
                total_movies = len(target_movie_files)
                grand_total_clips = 0

                with st.spinner("Умный анализ и нарезка фильмов (пропуск титров, обрезка черных полос, анти-Content ID)..."):
                    try:
                        for m_idx, m_path in enumerate(target_movie_files):
                            def chop_callback(current, total, msg, _m_idx=m_idx):
                                movie_frac = _m_idx / total_movies
                                inner_frac = (current / max(1, total)) / total_movies
                                prog_bar.progress(min(1.0, movie_frac + inner_frac))
                                stat_label.text(f"[Фильм {_m_idx+1}/{total_movies}] {msg}")

                            clips = chopper.batch_chop_movie(
                                video_path=m_path,
                                output_dir=target_clips_dir,
                                min_clip_len=5.5,
                                max_clip_len=11.5,
                                max_total_clips=max_clips_to_cut,
                                apply_anti_content_id=anti_cid,
                                category=chosen_cat,
                                skip_start_sec=float(skip_start_min * 60.0) if skip_start_min > 0 else None,
                                crop_top_right_watermark=crop_tr_watermark,
                                progress_callback=chop_callback
                            )
                            grand_total_clips += len(clips)

                        prog_bar.progress(1.0)
                        st.success(f"Готово! Из {total_movies} фильм(ов) успешно нарезано **{grand_total_clips} шотов** в папку `{target_clips_dir.name}/`!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Ошибка при нарезке фильма: {e}")

        # Библиотека уже нарезанных клипов
        st.divider()
        st.markdown(f"### 🎞️ Библиотека доступных шотов (`{target_clips_dir}`)")
        all_clips = sorted(target_clips_dir.glob("*.mp4"))

        if not all_clips:
            st.info("В библиотеке пока нет нарезанных клипов. Укажите файл фильма выше и нажмите «Нарезать фильм».")
        else:
            total_sec = len(all_clips) * 11.0  # примерная оценка
            st.success(f"В библиотеке доступно **{len(all_clips)} шотов** (суммарно ~{total_sec/60:.1f} минут видеоматериалов)")

            # Отображение превью в сетке
            cols_per_row = 4
            for i in range(0, min(24, len(all_clips)), cols_per_row):
                row_cols = st.columns(cols_per_row)
                for j in range(cols_per_row):
                    idx = i + j
                    if idx < len(all_clips):
                        c_file = all_clips[idx]
                        thumb = target_clips_dir / "thumbs" / f"{c_file.stem}.jpg"
                        with row_cols[j]:
                            if thumb.exists():
                                st.image(str(thumb), use_container_width=True)
                            st.caption(f"📹 {c_file.name}")

        # -----------------------------------------------------------------
        # БЛОК В: АРТЫ С WIKI / FANDOM (0% CONTENT ID, БЕЗ ТРАТЫ ТОКЕНОВ)
        # -----------------------------------------------------------------
        st.divider()
        # -----------------------------------------------------------------
        st.divider()
        with st.expander("🗂️ Постоянная библиотека фото СССР по темам (для точного совпадения со звуком)", expanded=True):
            st.caption("Один раз наполните тематические папки (`ussr_photo_library/`): Сталин, Ленин, Дзержинский, Берия, СМЕРШ/война, Вермахт, Москва, Советский народ, Арктика. При монтаже ИИ сам подберёт фото под смысл каждой главы!")
            from modules.ussr_photo_library import USSRPhotoLibrary, USSR_CATEGORIES
            u_lib = USSRPhotoLibrary()
            u_stats = u_lib.get_category_stats()
            stat_cols = st.columns(3)
            for idx_c, (ckey, cmeta) in enumerate(USSR_CATEGORIES.items()):
                with stat_cols[idx_c % 3]:
                    st.markdown(f"**`{ckey}/`** — {u_stats.get(ckey, 0)} фото  \n_{cmeta['title']}_")

            c_ulib1, c_ulib2, c_ulib3 = st.columns([1.2, 1.5, 1.2])
            with c_ulib1:
                per_cat_cnt = st.number_input("Фото на каждую папку:", min_value=5, max_value=40, value=15, step=5, key="ussr_lib_per_cat")
            with c_ulib2:
                st.write("")
                if st.button("📥 Наполнить все папки СССР уникальными фото", type="primary", use_container_width=True, key="btn_populate_ussr_lib"):
                    lib_prog = st.progress(0.0)
                    lib_stat = st.empty()
                    cats = list(USSR_CATEGORIES.keys())
                    total_added = 0
                    for ci, ck in enumerate(cats):
                        lib_prog.progress(ci / len(cats))
                        added, now_cnt = u_lib.populate_category(
                            ck,
                            target_count=int(per_cat_cnt),
                            progress_cb=lambda m: lib_stat.text(m)
                        )
                        total_added += added
                    lib_prog.progress(1.0)
                    st.success(f"Библиотека СССР пополнена! Добавлено {total_added} уникальных фото (всего в базе: {u_lib.total_photos()}).")
                    st.rerun()
            with c_ulib3:
                st.write("")
                if st.button("🧹 Проверить дубли в библиотеке", use_container_width=True, key="btn_dedup_ussr_lib"):
                    rm_tot = sum(u_lib.deduplicate_category(ck) for ck in USSR_CATEGORIES)
                    st.success(f"Удалено дубликатов: {rm_tot}. Всего уникальных фото: {u_lib.total_photos()}")
                    st.rerun()

        with st.expander("📷 Пакетный сбор архивных фото СССР / ВОВ по сценарию (50–80 шт. в 1 клик)", expanded=False):
            st.caption("ИИ проанализирует текущий сценарий, составит 20–30 поисковых запросов и автоматически скачает реальные архивные фото в `art_scenes/` для 50-минутного слайд-шоу.")
            ussr_target_cnt = st.slider("Сколько фото скачать:", min_value=20, max_value=90, value=60, step=10, key="ussr_batch_cnt")
            if st.button("📥 Скачать пачку архивных фото по сценарию", type="primary", use_container_width=True, key="btn_fetch_ussr_archive"):
                ctx_u = ""
                out_p = pm.project_dir / "lore_outline.json"
                if out_p.exists():
                    ctx_u = out_p.read_text(encoding="utf-8")
                if not ctx_u.strip():
                    ctx_u = pm.load_script()
                if not ctx_u.strip():
                    st.warning("Сначала составьте план или сценарий во вкладке 1.")
                else:
                    art_scenes_dir_u = pm.project_dir / "art_scenes"
                    art_scenes_dir_u.mkdir(parents=True, exist_ok=True)
                    u_prog = st.progress(0.0)
                    u_stat = st.empty()
                    try:
                        import importlib, hashlib
                        import numpy as np
                        import modules.lore_script_generator
                        import modules.web_image_search
                        from PIL import Image
                        importlib.reload(modules.lore_script_generator)

                        def _img_dhash(img_p: Path) -> str:
                            with Image.open(img_p) as im_d:
                                im_d = im_d.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
                                arr = np.asarray(im_d)
                                return "".join("1" if b else "0" for b in (arr[:, 1:] > arr[:, :-1]).flatten())

                        seen_urls = set()
                        seen_md5 = set()
                        seen_dhash = []
                        for old_f in art_scenes_dir_u.iterdir():
                            if old_f.is_file() and old_f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                                try:
                                    seen_md5.add(hashlib.md5(old_f.read_bytes()).hexdigest())
                                    seen_dhash.append(_img_dhash(old_f))
                                except Exception:
                                    pass

                        n_queries = max(10, ussr_target_cnt // 3)
                        u_stat.text("Подбор архивных запросов через Gemini...")
                        queries = modules.lore_script_generator.LoreScriptGenerator(GeminiClient(model_name=model_name)).suggest_ussr_archive_queries(ctx_u, count=n_queries)
                        searcher = modules.web_image_search.WebImageSearcher()
                        saved = 0
                        skipped_dups = 0
                        for qi, q in enumerate(queries):
                            if saved >= ussr_target_cnt:
                                break
                            u_prog.progress(min(1.0, (qi + 1) / max(1, len(queries))))
                            u_stat.text(f"Поиск [{qi+1}/{len(queries)}]: {q} (уникальных {saved}, дублей отсеяно {skipped_dups})")
                            hits = searcher.search(q, engine="all", limit=8)
                            got_for_q = 0
                            for hi, h in enumerate(hits):
                                if saved >= ussr_target_cnt or got_for_q >= 3:
                                    break
                                img_u = h.get("image_url", "")
                                if not img_u or img_u in seen_urls:
                                    skipped_dups += 1
                                    continue
                                seen_urls.add(img_u)
                                dest = art_scenes_dir_u / f"ussr_{qi+1:02d}_{hi+1}.jpg"
                                try:
                                    searcher.download_image(img_u, dest, thumb_url=h.get("thumb_url"))
                                    f_md5 = hashlib.md5(dest.read_bytes()).hexdigest()
                                    if f_md5 in seen_md5:
                                        dest.unlink(missing_ok=True)
                                        skipped_dups += 1
                                        continue
                                    with Image.open(dest) as im_chk:
                                        if im_chk.width < 450 or im_chk.height < 300:
                                            dest.unlink(missing_ok=True)
                                            continue
                                    dh = _img_dhash(dest)
                                    if any(sum(a != b for a, b in zip(dh, prev)) <= 4 for prev in seen_dhash):
                                        dest.unlink(missing_ok=True)
                                        skipped_dups += 1
                                        continue
                                    seen_md5.add(f_md5)
                                    seen_dhash.append(dh)
                                    saved += 1
                                    got_for_q += 1
                                except Exception:
                                    dest.unlink(missing_ok=True)
                        u_prog.progress(1.0)
                        st.success(f"Готово! Скачано {saved} уникальных архивных фото в `art_scenes/` (отсеяно дублей: {skipped_dups}).")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Ошибка пакетного сбора: {e}")

            if st.button("🧹 Удалить дубликаты фото в art_scenes/", use_container_width=True, key="btn_dedup_art_scenes"):
                import hashlib, numpy as np
                from PIL import Image
                art_d = pm.project_dir / "art_scenes"
                if art_d.exists():
                    seen_m, seen_dh, rm_cnt = set(), [], 0
                    for f_i in sorted(art_d.iterdir()):
                        if not (f_i.is_file() and f_i.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")):
                            continue
                        try:
                            m = hashlib.md5(f_i.read_bytes()).hexdigest()
                            with Image.open(f_i) as im_d:
                                arr = np.asarray(im_d.convert("L").resize((9, 8), Image.Resampling.LANCZOS))
                                dh = "".join("1" if b else "0" for b in (arr[:, 1:] > arr[:, :-1]).flatten())
                            if m in seen_m or any(sum(a != b for a, b in zip(dh, prev)) <= 4 for prev in seen_dh):
                                f_i.unlink(missing_ok=True)
                                rm_cnt += 1
                            else:
                                seen_m.add(m)
                                seen_dh.append(dh)
                        except Exception:
                            f_i.unlink(missing_ok=True)
                            rm_cnt += 1
                    st.success(f"Удалено дубликатов: {rm_cnt}, осталось уникальных: {len(seen_dh)}")
                    st.rerun()

        with st.expander("🖼️ Арты с Wiki / Fandom (0% Content ID, без генерации ИИ и траты токенов)", expanded=True):
            st.caption("Скачивает готовые иллюстрации из энциклопедий (lotr.fandom.com, shadowofwar.fandom.com, harrypotter.fandom.com) в папку `art_scenes/` проекта.")
            art_scenes_dir = pm.project_dir / "art_scenes"
            art_scenes_dir.mkdir(parents=True, exist_ok=True)

            is_hp_wiki = any(w in pm.project_dir.name.lower() for w in ["hp", "potter", "hogwarts"])
            wiki_uni = st.radio(
                "База Wiki для поиска:",
                ["💍 Властелин Колец (lotr.fandom + shadowofwar)", "⚡ Гарри Поттер (harrypotter.fandom)"],
                index=1 if is_hp_wiki else 0,
                horizontal=True,
                key="wiki_art_universe"
            )
            default_wiki_topics = (
                "Хогвартс\nГодрик Гриффиндор\nСалазар Слизерин\nКандида Когтевран\nПенелопа Пуффендуй\nАльбус Дамблдор\nЗапретный лес"
                if wiki_uni.startswith("⚡")
                else "Эру Илуватар\nАйнулиндалэ\nМелькор\nВалинор\nСильмариллы\nГондолин\nБерен и Лутиэн\nНуменор"
            )
            wiki_topics_txt = st.text_area(
                "Список тем/персонажей ИЛИ прямых ссылок на статьи Wiki (каждая с новой строки):",
                value=default_wiki_topics,
                height=130,
                key="wiki_art_topics_input"
            )
            max_per_topic = st.slider("Максимум артов с каждой статьи:", min_value=1, max_value=6, value=3, key="wiki_max_per_topic")
            wiki_proxy_url = st.text_input(
                "Прокси для Wiki/Fandom (опционально, например http://user:pass@ip:port или socks5://ip:port):",
                value=os.environ.get("WIKI_PROXY", ""),
                placeholder="http://login:pass@1.2.3.4:8080  или  socks5://127.0.0.1:10808",
                key="wiki_art_proxy_input"
            )

            if st.button("📥 Скачать арты с Wiki в проект", type="primary", use_container_width=True, key="btn_fetch_wiki_arts"):
                lines = [ln.strip() for ln in wiki_topics_txt.splitlines() if ln.strip()]
                if not lines:
                    st.warning("Введите хотя бы одну тему или ссылку на статью Wiki.")
                else:
                    import importlib
                    import modules.wiki_art_fetcher
                    importlib.reload(modules.wiki_art_fetcher)
                    fetcher = modules.wiki_art_fetcher.WikiArtFetcher(proxy_url=wiki_proxy_url.strip() or None)
                    p_wiki = st.progress(0.0)
                    s_wiki = st.empty()

                    def _w_cb(pct, msg):
                        p_wiki.progress(min(1.0, pct))
                        s_wiki.text(msg)

                    with st.spinner("Загрузка крупных иллюстраций со страниц Wiki..."):
                        saved_arts = fetcher.fetch_arts_for_topics(
                            topics_or_urls=lines,
                            dest_dir=art_scenes_dir,
                            universe="harry_potter" if wiki_uni.startswith("⚡") else "lotr",
                            max_per_topic=max_per_topic,
                            progress_callback=_w_cb
                        )
                    st.success(f"Готово! В `art_scenes/` добавлено {len(saved_arts)} артов.")
                    st.rerun()

            art_uploads = st.file_uploader(
                "Или загрузите свои арты/картины (.jpg / .png / .webp) в `art_scenes/`:",
                type=["jpg", "jpeg", "png", "webp"],
                accept_multiple_files=True,
                key="art_scenes_uploader"
            )
            if art_uploads:
                for au in art_uploads:
                    (art_scenes_dir / au.name).write_bytes(au.getvalue())
                st.success(f"Добавлено {len(art_uploads)} изображений!")

            existing_arts = sorted([
                f for f in art_scenes_dir.iterdir()
                if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
            ])
            if existing_arts:
                st.success(f"В папке `art_scenes/` сейчас **{len(existing_arts)} артов** (хватит для сборки без единого кадра из фильма!).")
                a_cols = st.columns(4)
                for a_i, a_file in enumerate(existing_arts[:24]):
                    with a_cols[a_i % 4]:
                        st.image(str(a_file), use_container_width=True)
                        if st.button("🗑️ Убрать", key=f"del_art_{a_file.name}", use_container_width=True):
                            a_file.unlink(missing_ok=True)
                            st.rerun()

    # =========================================================================
    # ВКЛАДКА 3: ОЗВУЧКА & ЭМБИЕНТ
    # =========================================================================
    with tab_tts:
        st.subheader("🎙️ 3. Студийная нейроозвучка Storytelling (VoxCPM 2 / XTTS) & Эмбиент костра")
        st.caption("Живой студийный голос 48 kHz на вашей RTX 4060 Ti без артефактов склейки и паразитных «С», с автосохранением глав и сведением с костром.")

        import importlib
        import modules.coqui_tts_client
        import modules.voxcpm_client
        import modules.voicestudio_client
        importlib.reload(modules.coqui_tts_client)
        importlib.reload(modules.voxcpm_client)
        importlib.reload(modules.voicestudio_client)
        from modules.coqui_tts_client import CoquiTTSClient
        from modules.voxcpm_client import VoxCPMClient
        from modules.voicestudio_client import VoiceStudioClient

        vs_client = VoiceStudioClient()
        xtts_client = CoquiTTSClient()
        vox_client = VoxCPMClient()
        is_vs_on = vs_client.is_running()
        is_xtts_on = xtts_client.is_running()
        is_vox_on = vox_client.is_running()
        is_vox_installed = vox_client.is_installed()

        st.markdown("### 🎤 Часть 1: Озвучка летописца")
        engine_choice = st.radio(
            "Движок синтеза речи:",
            [
                "🔥 Локальный F5-TTS / XTTS (RTX 4060 Ti • Чистые русские ударения)",
                "🎙️ VoiceStudio (OmniVoice • Мягкий клон эталона • RTX 4060 Ti)",
                "🌟 OpenBMB VoxCPM 2 (48 kHz Studio Storytelling • RTX 4060 Ti)",
                "⚡ Microsoft Edge-TTS (Облако • Резервный)"
            ],
            index=0 if is_xtts_on else (1 if is_vs_on else 2),
            horizontal=False,
            key="lore_tts_engine_radio"
        )
        use_voicestudio = engine_choice.startswith("🎙️")
        use_voxcpm = engine_choice.startswith("🌟")
        use_xtts = engine_choice.startswith("🔥")

        selected_vs_voice = "narrator_calm_ru"
        vs_speed = 0.98
        vs_steps = 12
        vs_denoise = False
        selected_xtts_voice = None
        vox_style_prompt = ""
        xtts_speed = 0.94
        edge_voice_choice = "ru-RU-DmitryNeural"
        edge_rate_choice = "-5%"

        if use_voicestudio:
            if is_vs_on:
                st.success("🟢 **VoiceStudio сервер активен (`http://127.0.0.1:3900`)** — локальный OmniVoice на RTX 4060 Ti, без лимитов.")
                vs_voices = vs_client.list_available_voices()
                c_vs1, c_vs2 = st.columns([2, 1])
                with c_vs1:
                    if vs_voices:
                        def_vs_idx = 0
                        for idx_v, v_item in enumerate(vs_voices):
                            if "narrator_calm" in v_item["name"].lower():
                                def_vs_idx = idx_v
                                break
                        chosen_vs_idx = st.selectbox(
                            "Клонированный голос в VoiceStudio:",
                            range(len(vs_voices)),
                            index=def_vs_idx,
                            format_func=lambda i: f"🎙️ {vs_voices[i]['title']}",
                            key="lore_vs_voice_select"
                        )
                        selected_vs_voice = vs_voices[chosen_vs_idx]["id"]
                    else:
                        st.warning("Профили в VoiceStudio не найдены — будет использован `narrator_calm_ru`.")
                with c_vs2:
                    vs_speed = st.slider(
                        "Темп речи (VoiceStudio):",
                        min_value=0.85,
                        max_value=1.08,
                        value=0.98,
                        step=0.01,
                        help="Эталонный голос уже спокойный — оптимально 0.96–1.00.",
                        key="lore_vs_speed"
                    )
                    vs_steps = st.select_slider(
                        "Скорость / качество (steps):",
                        options=[12, 16, 20, 24, 32],
                        value=20,
                        help="20–24 = максимальное сходство с эталоном (без эффекта «бочки»), 16 = быстрее.",
                        key="lore_vs_steps"
                    )
                    vs_denoise = st.checkbox(
                        "Шумодав на каждый чанк",
                        value=False,
                        help="Отключено, чтобы сохранялся естественный тёплый фон исходного голоса.",
                        key="lore_vs_denoise"
                    )
            else:
                st.warning("🔴 **VoiceStudio не запущен.** Откройте приложение `VoiceStudio` из меню «Пуск», чтобы заработал локальный сервер `:3900`.")

        elif use_voxcpm:
            if is_vox_on:
                v_info = vox_client.get_server_info()
                loaded_tag = "в VRAM" if v_info.get("loaded") else "готов к автозагрузке"
                st.success(
                    f"🟢 **VoxCPM 2 сервер активен ({loaded_tag}):** `{v_info.get('gpu', 'RTX 4060 Ti')}` • "
                    f"`48 000 Hz AudioVAE V2` (чистое клонирование тембра без склеек референса)"
                )
            elif is_vox_installed:
                st.info(
                    "🔵 **VoxCPM 2 установлен (`.venv_voxcpm`).** Фоновый GPU-сервер запустится **автоматически** при нажатии кнопки озвучки "
                    "(и сам освободит VRAM от F5-TTS)."
                )
            else:
                st.warning("⚪ Окружение `.venv_voxcpm` еще доустанавливается. Подождите минуту и обновите страницу (`R`).")

            avail_voices = vox_client.list_available_voices()
            c_vv1, c_vv2 = st.columns([2, 1])
            with c_vv1:
                if avail_voices:
                    def_v_idx = 0
                    for idx_v, v_item in enumerate(avail_voices):
                        if "bodi" in v_item["id"].lower():
                            def_v_idx = idx_v
                            break
                        if "dmitry" in v_item["id"].lower() or "studio" in v_item["id"].lower():
                            def_v_idx = idx_v
                    chosen_v_idx = st.selectbox(
                        "Тембр голоса сказителя (из assets/voices):",
                        range(len(avail_voices)),
                        index=def_v_idx,
                        format_func=lambda i: f"🎙️ {avail_voices[i]['title']} ({avail_voices[i]['id']})",
                        key="lore_vox_voice_select"
                    )
                    selected_xtts_voice = avail_voices[chosen_v_idx]["id"]

                    style_keys = list(VoxCPMClient.STYLE_PRESETS.keys())
                    sel_style_idx = st.selectbox(
                        "Манера подачи (Storytelling Style):",
                        range(len(style_keys)),
                        index=0,
                        format_func=lambda i: VoxCPMClient.STYLE_PRESETS[style_keys[i]]["label"],
                        key="lore_vox_style_select"
                    )
                    vox_style_prompt = VoxCPMClient.STYLE_PRESETS[style_keys[sel_style_idx]]["prompt"]

                    with st.expander("🔊 Прослушать образец / создать новый голос по промпту (Voice Design)"):
                        st.audio(avail_voices[chosen_v_idx]["path"])
                        st.markdown("**✨ Сгенерировать новый голос из описания (Voice Design):**")
                        vd_name = st.text_input("Имя нового голоса (латиницей):", value="epic_narrator", key="vd_name_inp")
                        vd_prompt = st.text_area(
                            "Промпт характера голоса (на английском):",
                            value="A mature male narrator with a deep, velvety baritone voice, rich resonance, and a calm, majestic cadence.",
                            height=70,
                            key="vd_prompt_inp"
                        )
                        if st.button("✨ Создать голос в assets/voices/", key="vd_create_btn"):
                            with st.spinner("Генерация эталонного образца голоса (48 kHz)..."):
                                try:
                                    created_v = vox_client.create_voice_by_design(vd_name, vd_prompt)
                                    st.success(f"Голос `{created_v.name}` создан!")
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Ошибка Voice Design: {e}")

                        st.divider()
                        new_v_upload = st.file_uploader(
                            "Или загрузить свой образец голоса (.wav или .mp3, 6–15 сек чистой речи):",
                            type=["wav", "mp3"],
                            key="lore_vox_voice_upload"
                        )
                        if new_v_upload is not None:
                            saved_vp = xtts_client.save_voice_sample(new_v_upload.name, new_v_upload.getvalue())
                            st.success(f"Голос `{saved_vp.name}` добавлен в библиотеку!")
                else:
                    st.error("В папке `assets/voices/` нет образцов голоса.")

            with c_vv2:
                xtts_speed = st.slider(
                    "Темп сказителя:",
                    min_value=0.84,
                    max_value=1.05,
                    value=0.94,
                    step=0.01,
                    key="lore_vox_speed_slider",
                    help="0.92–0.95 — спокойный глубокий ритм для засыпания; 1.00 — естественный темп модели."
                )

        elif use_xtts:
            s_info = xtts_client.get_server_info() if is_xtts_on else {}
            if is_xtts_on:
                st.success(
                    f"🟢 **Локальный GPU-сервер F5-TTS активен:** `{s_info.get('gpu', 'RTX 4060 Ti')}` • "
                    f"Модель: `{s_info.get('model', 'f5_tts_russian_v4')}` (референсы очищены от «С» + мягкие фейды)"
                )
            else:
                st.warning(
                    "⚪ **Сервер F5-TTS сейчас не запущен.** "
                    "Запустите `start_xtts.bat` в папке проекта или используйте VoxCPM 2 выше."
                )

            avail_voices = xtts_client.list_available_voices()
            c_xv1, c_xv2 = st.columns([2, 1])
            with c_xv1:
                if avail_voices:
                    def_v_idx = 0
                    for idx_v, v_item in enumerate(avail_voices):
                        if "dmitry" in v_item["id"].lower() or "studio" in v_item["id"].lower():
                            def_v_idx = idx_v
                            break
                    chosen_v_idx = st.selectbox(
                        "Голос сказителя (образец из assets/voices):",
                        range(len(avail_voices)),
                        index=def_v_idx,
                        format_func=lambda i: f"🎙️ {avail_voices[i]['title']} ({avail_voices[i]['id']})",
                        key="lore_xtts_voice_select"
                    )
                    selected_xtts_voice = avail_voices[chosen_v_idx]["id"]
                    with st.expander("🔊 Прослушать образец выбранного голоса / загрузить новый голос"):
                        st.audio(avail_voices[chosen_v_idx]["path"])
                        new_v_upload = st.file_uploader(
                            "Загрузить новый образец голоса диктора (.wav или .mp3, 6–15 сек чистой речи):",
                            type=["wav", "mp3"],
                            key="lore_xtts_voice_upload"
                        )
                        if new_v_upload is not None:
                            saved_vp = xtts_client.save_voice_sample(new_v_upload.name, new_v_upload.getvalue())
                            st.success(f"Голос `{saved_vp.name}` добавлен в библиотеку! Обновите выбор выше.")
                else:
                    st.error("В папке `assets/voices/` нет образцов голоса.")

            with c_xv2:
                xtts_speed = st.slider(
                    "Темп сказителя (F5 Speed):",
                    min_value=0.82,
                    max_value=1.05,
                    value=0.93,
                    step=0.01,
                    help="0.90–0.94 — размеренный глубокий темп для усыпляющих историй у костра; 1.00 — обычная скорость."
                )
        else:
            c_v1, c_v2 = st.columns(2)
            with c_v1:
                edge_voice_choice = st.selectbox(
                    "Голос летописца (Edge):",
                    ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural"],
                    index=0,
                    key="lore_tts_voice_choice"
                )
            with c_v2:
                edge_rate_choice = st.selectbox(
                    "Темп речи:",
                    ["-8%", "-5%", "+0%", "+5%"],
                    index=1,
                    key="lore_tts_rate_choice"
                )

        # Режим озвучки длинного эпоса
        existing_chs = sorted(pm.chapters_dir.glob("chapter_*.txt"))
        tts_mode_options = [
            "📚 Все главы по очереди с автосохранением и склейкой (Рекомендуется для 1–2 ч видео)",
            "📜 Весь объединенный сценарий одним файлом (script.md)",
            "📄 Конкретную главу (быстрый тест голоса / сравнение VoxCPM 2 и F5-TTS)"
        ]
        tts_mode = st.radio(
            "Режим озвучки:",
            tts_mode_options,
            index=0 if existing_chs else 1,
            key="lore_tts_mode_radio"
        )

        chapters_audio_dir = pm.audio_dir / "chapters"
        chapters_audio_dir.mkdir(parents=True, exist_ok=True)
        target_audio_name = "sleep_lore_narration_full.mp3"
        force_revoice = True

        if tts_mode.startswith("📚"):
            voiced_cnt = sum(1 for f in existing_chs if (chapters_audio_dir / f"{f.stem}.mp3").exists())
            st.info(
                f"Найдено глав: **{len(existing_chs)}** | Уже озвучено на диске: **{voiced_cnt}/{len(existing_chs)}**. "
                f"При запуске все главы будут озвучены заново под актуальный сценарий и объединены в `sleep_lore_narration_full.mp3`."
            )
        elif tts_mode.startswith("📄"):
            if existing_chs:
                ch_map = {f.name: f for f in existing_chs}
                selected_ch_f = st.selectbox("Выберите главу для озвучки:", list(ch_map.keys()))
                target_audio_name = f"sleep_lore_{Path(selected_ch_f).stem}.mp3"
            else:
                st.warning("Главы в папке `chapters/` пока не созданы.")

        # Настройки фоновой мелодии / эмбиента (накладывается сразу после озвучки или вручную)
        mixer = AmbientMixer()
        ambients = mixer.list_available_ambients()
        master_audio_file = pm.audio_dir / "sleep_lore_master_audio.mp3"

        with st.expander("🎵 Фоновая мелодия / эмбиент поверх озвучки", expanded=True):
            auto_mix_ambient = st.checkbox(
                "🎶 Сразу автоматически накладывать фоновую мелодию поверх готовой озвучки",
                value=True,
                key="lore_auto_mix_amb"
            )
            c_amb1, c_amb2 = st.columns([2, 1])
            with c_amb1:
                amb_names = [a["name"] for a in ambients]
                sel_amb_idx = st.selectbox(
                    "Фоновая звуковая подложка:",
                    range(len(ambients)),
                    format_func=lambda i: amb_names[i],
                    key="lore_ambient_select"
                )
                chosen_ambient = ambients[sel_amb_idx]
                st.caption(chosen_ambient["description"])
            with c_amb2:
                amb_vol = st.slider("Громкость фона (%):", min_value=4, max_value=30, value=10, step=1, key="lore_amb_vol_slider")

            custom_upload = st.file_uploader("Или загрузите свою фоновую мелодию (.mp3):", type=["mp3"], key="ambient_custom_upload")
            chosen_amb_path = None
            if custom_upload:
                saved_custom = mixer.assets_dir / custom_upload.name
                saved_custom.write_bytes(custom_upload.read())
                chosen_amb_path = saved_custom
                st.success(f"Загружен: {custom_upload.name}")
            elif chosen_ambient.get("path"):
                chosen_amb_path = Path(chosen_ambient["path"])

        btn_disabled = (use_voicestudio and not is_vs_on) or (use_xtts and not is_xtts_on) or (use_voxcpm and not is_vox_installed)
        if st.button("🎙️ Запустить озвучку диктором", type="primary", use_container_width=True, disabled=btn_disabled):
            p_bar = st.progress(0.0)
            status_box = st.empty()

            def run_single_synthesis(raw_txt: str, dest_file: Path, prefix_label: str = ""):
                def _cb(curr, total, preview):
                    p_bar.progress(min(1.0, curr / max(1, total)))
                    status_box.text(f"{prefix_label}{preview}")

                if use_voicestudio:
                    vs_client.synthesize_to_file(
                        text=raw_txt,
                        output_path=dest_file,
                        voice_sample_name=selected_vs_voice,
                        language="ru",
                        speed=vs_speed,
                        num_step=vs_steps,
                        denoise=vs_denoise,
                        resume_cache=True,
                        progress_callback=_cb
                    )
                elif use_voxcpm:
                    vox_client.synthesize_to_file(
                        text=raw_txt,
                        output_path=dest_file,
                        voice_sample_name=selected_xtts_voice,
                        style_prompt=vox_style_prompt,
                        speed=xtts_speed,
                        resume_cache=True,
                        progress_callback=_cb
                    )
                elif use_xtts:
                    xtts_client.synthesize_to_file(
                        text=raw_txt,
                        output_path=dest_file,
                        voice_sample_name=selected_xtts_voice,
                        language="ru",
                        speed=xtts_speed,
                        resume_cache=True,
                        progress_callback=_cb
                    )
                else:
                    tts_edge = TTSSynthesizer(voice=edge_voice_choice, rate=edge_rate_choice)
                    tts_edge.synthesize_to_file(raw_txt, dest_file, progress_callback=_cb)

            try:
                if tts_mode.startswith("📚"):
                    if not existing_chs:
                        st.error("Сначала сгенерируйте главы во вкладке '1. Сценарий эпоса'.")
                    else:
                        chapter_mp3s: List[Path] = []
                        with st.spinner("Поглавная студийная озвучка на GPU..."):
                            for idx_c, ch_txt_path in enumerate(existing_chs):
                                ch_mp3 = chapters_audio_dir / f"{ch_txt_path.stem}.mp3"
                                if not force_revoice and ch_mp3.exists() and ch_mp3.stat().st_size > 5000:
                                    chapter_mp3s.append(ch_mp3)
                                    continue
                                raw_ch_text = ch_txt_path.read_text(encoding="utf-8")
                                if not raw_ch_text.strip():
                                    continue
                                run_single_synthesis(
                                    raw_ch_text,
                                    ch_mp3,
                                    prefix_label=f"[Глава {idx_c+1}/{len(existing_chs)}] "
                                )
                                chapter_mp3s.append(ch_mp3)

                            # Бесшовная склейка всех озвученных глав в мастер-файл диктора
                            out_full = pm.audio_dir / "sleep_lore_narration_full.mp3"
                            status_box.text("Склейка всех озвученных глав в единую аудиокнигу...")
                            import subprocess, imageio_ffmpeg
                            ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
                            concat_txt = chapters_audio_dir / "_concat_chapters.txt"
                            concat_lines = [f"file '{p.resolve().as_posix()}'" for p in chapter_mp3s]
                            concat_txt.write_text("\n".join(concat_lines), encoding="utf-8")
                            subprocess.run(
                                [ff_exe, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(out_full)],
                                capture_output=True, text=True, errors="ignore"
                            )
                            concat_txt.unlink(missing_ok=True)
                        if auto_mix_ambient and chosen_amb_path and out_full.exists():
                            status_box.text("Наложение фоновой мелодии поверх озвучки...")
                            mixer.mix_voice_and_ambient(
                                voice_path=out_full,
                                ambient_path=chosen_amb_path,
                                output_path=master_audio_file,
                                ambient_volume=amb_vol / 100.0,
                                voice_volume=1.0
                            )
                        p_bar.progress(1.0)
                        st.success(f"Все главы ({len(chapter_mp3s)} шт.) озвучены и объединены в `{out_full.name}`!")
                        st.rerun()

                elif tts_mode.startswith("📜"):
                    text_to_speak = pm.load_script()
                    if not text_to_speak.strip():
                        st.error("Общий сценарий `script.md` пуст. Объедините главы во вкладке 1 или выберите режим 'Все главы по очереди'.")
                    else:
                        out_audio = pm.audio_dir / target_audio_name
                        with st.spinner("Синтез речи на RTX 4060 Ti..."):
                            run_single_synthesis(text_to_speak, out_audio)
                        if auto_mix_ambient and chosen_amb_path and out_audio.exists():
                            mixer.mix_voice_and_ambient(
                                voice_path=out_audio,
                                ambient_path=chosen_amb_path,
                                output_path=master_audio_file,
                                ambient_volume=amb_vol / 100.0,
                                voice_volume=1.0
                            )
                        st.success(f"Озвучка готова! Сохранено в `{out_audio.name}`")
                        st.rerun()

                else:
                    if not existing_chs:
                        st.error("Нет глав для озвучки.")
                    else:
                        ch_path = pm.chapters_dir / selected_ch_f
                        text_to_speak = ch_path.read_text(encoding="utf-8")
                        out_audio = pm.audio_dir / target_audio_name
                        with st.spinner(f"Озвучка {selected_ch_f} на RTX 4060 Ti..."):
                            run_single_synthesis(text_to_speak, out_audio)
                        # Также копируем в chapters/, чтобы не переозвучивать при общей сборке
                        import shutil
                        shutil.copy2(out_audio, chapters_audio_dir / f"{ch_path.stem}.mp3")
                        st.success(f"Глава озвучена! Сохранено в `{out_audio.name}`")
                        st.rerun()

            except Exception as e:
                st.error(f"Ошибка синтеза: {e}")

        # Плеер чистой начитки
        narration_file = pm.audio_dir / target_audio_name
        if not narration_file.exists() and (pm.audio_dir / "sleep_lore_narration_full.mp3").exists():
            narration_file = pm.audio_dir / "sleep_lore_narration_full.mp3"
        if narration_file.exists():
            st.markdown(f"**🎧 Чистая дикторская речь:** `{narration_file.name}`")
            st.audio(str(narration_file))
            if st.button("🎧 Наложить / обновить фоновую мелодию на готовую озвучку", use_container_width=True, key="btn_manual_mix_amb"):
                if not chosen_amb_path:
                    st.error("Выберите фоновую мелодию выше.")
                else:
                    with st.spinner("Наложение фоновой мелодии через FFmpeg..."):
                        try:
                            mixer.mix_voice_and_ambient(
                                voice_path=narration_file,
                                ambient_path=chosen_amb_path,
                                output_path=master_audio_file,
                                ambient_volume=amb_vol / 100.0,
                                voice_volume=1.0
                            )
                            st.success("Фоновая мелодия наложена!")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Ошибка сведения: {e}")

        if master_audio_file.exists():
            st.markdown("#### 🌟 Финальная дорожка (Голос + Мелодия):")
            st.audio(str(master_audio_file))

    # =========================================================================
    # ВКЛАДКА 4: СБОРКА 2-ЧАСОВОГО ВИДЕО
    # =========================================================================
    with tab_montage:
        st.subheader("🎞️ 4. Высокоскоростная сборка 2-часового видео (Анти-Content ID)")
        st.caption("Автоматически склеивает видеошоты из библиотеки под длительность аудиокниги. Благодаря аппаратному Stream Copy 2-часовое видео монтируется всего за 1 минуту!")

        narr_full = pm.audio_dir / "sleep_lore_narration_full.mp3"
        master_aud = pm.audio_dir / "sleep_lore_master_audio.mp3"
        if master_aud.exists() and (not narr_full.exists() or master_aud.stat().st_mtime >= narr_full.stat().st_mtime):
            final_audio = master_aud
        else:
            final_audio = narr_full

        import importlib
        import modules.video_editor
        importlib.reload(modules.video_editor)
        editor = modules.video_editor.VideoEditor()

        montage_source = st.radio(
            "Откуда брать видеоряд для сборки:",
            [
                "🗂️ Тематическая библиотека СССР (ussr_photo_library/ • автоподбор по смыслу глав и звука!)",
                "🖼️ Арты с Wiki / иллюстрации проекта (art_scenes/ • 0% Content ID, Ken Burns на RTX GPU)",
                "📂 Клипы текущего проекта (clips/)",
                "💍 Библиотека: Властелин Колец (clips_library/lotr/)",
                "⚡ Библиотека: Гарри Поттер (clips_library/harry_potter/)",
                "🌌 Библиотека: Звёздные Войны (clips_library/star_wars/)",
            ],
            index=1 if (pm.project_dir / "art_scenes").exists() and any((pm.project_dir / "art_scenes").glob("*.*")) else 0,
            horizontal=False,
            key="montage_clips_source"
        )
        use_ussr_semantic = montage_source.startswith("🗂️")
        use_art_slideshow = montage_source.startswith("🖼️") or use_ussr_semantic
        art_scenes_dir = pm.project_dir / "art_scenes"
        art_scenes_dir.mkdir(parents=True, exist_ok=True)

        if montage_source.startswith("💍"):
            montage_clips_dir = config.BASE_DIR / "clips_library" / "lotr"
        elif montage_source.startswith("⚡"):
            montage_clips_dir = config.BASE_DIR / "clips_library" / "harry_potter"
        elif montage_source.startswith("🌌"):
            montage_clips_dir = config.BASE_DIR / "clips_library" / "star_wars"
        else:
            montage_clips_dir = pm.clips_dir

        montage_clips_dir.mkdir(parents=True, exist_ok=True)
        if use_ussr_semantic:
            from modules.ussr_photo_library import USSRPhotoLibrary
            _ulib_cnt = USSRPhotoLibrary().total_photos()
            clips = [Path("ussr_photo_library")] * _ulib_cnt if _ulib_cnt > 0 else []
        else:
            clips = sorted(
                [f for f in art_scenes_dir.iterdir() if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
                if use_art_slideshow
                else montage_clips_dir.glob("*.mp4")
            )

        c_stat1, c_stat2 = st.columns(2)
        with c_stat1:
            if final_audio.exists():
                a_dur = editor.get_audio_duration(final_audio)
                st.success(f"🎵 Аудиодорожка: `{final_audio.name}` ({a_dur/60:.1f} мин)")
            else:
                st.warning("⚠️ Аудиодорожка пока не создана во вкладке 3.")

        with c_stat2:
            if use_ussr_semantic:
                st.info(f"🗂️ Тематическая база СССР: **{len(clips)} фото** (подбор по смыслу глав)")
            elif use_art_slideshow:
                st.info(f"🖼️ Доступно артов: **{len(clips)} шт** в `art_scenes/`")
            else:
                st.info(f"🎞️ Доступно шотов: **{len(clips)} шт** в `{montage_clips_dir}`")

        slide_dur_sec = 16
        clip_max_dur = None
        if use_art_slideshow:
            slide_dur_sec = st.slider("Длительность показа каждого арта (сек):", min_value=10, max_value=30, value=16, step=2, key="art_slide_dur")
        else:
            clip_len_mode = st.selectbox(
                "✂️ Длительность каждого видеофрагмента (защита от Content ID):",
                [
                    "3.5 сек (Усиленная защита от Content ID — рекомендуем)",
                    "3.0 сек (Максимальная защита от Content ID)",
                    "4.0 сек (Баланс)",
                    "Полная длина (~10–12 сек, уже в кэше)",
                ],
                index=0,
                key="sleep_lore_clip_dur_mode"
            )
            if clip_len_mode.startswith("3.5"):
                clip_max_dur = 3.5
            elif clip_len_mode.startswith("3.0"):
                clip_max_dur = 3.0
            elif clip_len_mode.startswith("4.0"):
                clip_max_dur = 4.0

        final_video_out = pm.project_dir / "final_sleep_lore_video.mp4"

        anti_cid_frame = st.checkbox(
            "🛡️ Усиленная защита от блокировки YouTube Content ID (Звёздный фон + окно 85% + зеркало + фильтр)",
            value=True,
            key="sleep_lore_anti_cid_frame",
            help="Помещает видеофрагменты в большое яркое окно (85% экрана) поверх звёздного фона, отражает по горизонтали и накладывает лёгкий фильтр + зерно. Надёжно защищает от блокировок YouTube."
        )
        bfme2_frame_file = Path("assets/frames/bfme2_green_frame_loop.mp4")
        use_bfme2_frame = st.checkbox(
            "💍 Зелёная рамка Battle for Middle-earth II с крутящимся Кольцом внизу (для Властелина Колец)",
            value=False,
            key="sleep_lore_bfme2_frame",
            help="Помещает арты или нарезанные сцены внутрь оригинальной зелёной рамки из игры BFME2 с вращающимся золотым Кольцом Всевластия внизу."
        )
        use_bw_film = st.checkbox(
            "🎞️ Чёрно-белый советский кинофильтр (единый документальный стиль СССР)",
            value=False,
            key="sleep_lore_bw_film",
            help="Приводит все цветные и архивные фото к единому контрастному чёрно-белому стилю документального кино."
        )
        sparks_file = Path("assets/overlays/stardust_loop.mp4")
        use_sparks_overlay = st.checkbox(
            "✨ Добавить лёгкие золотые искры поверх видео (Звёздная пыль)",
            value=True,
            key="sleep_lore_sparks_overlay",
            help="Деликатные мерцающие золотые искорки, медленно плывущие поверх всего видео."
        )
        sparks_path_arg = sparks_file if (use_sparks_overlay and sparks_file.exists()) else None
        custom_bg_up = st.file_uploader(
            "🖼️ Свой задний фон (опционально, JPG/PNG 1920×1080 — если не выбрано, используется тёмный звёздный фон):",
            type=["jpg", "jpeg", "png"],
            key="sleep_lore_custom_bg"
        )
        custom_bg_path = None
        if use_bfme2_frame and bfme2_frame_file.exists():
            custom_bg_path = bfme2_frame_file
        elif custom_bg_up:
            custom_bg_path = pm.project_dir / "custom_sleep_bg.jpg"
            custom_bg_path.write_bytes(custom_bg_up.getvalue())

        if st.button("🚀 Смонтировать длинное видео", type="primary", use_container_width=True):
            if not final_audio.exists():
                st.error("Создайте аудио во вкладке '3. Озвучка & Эмбиент'.")
            elif not clips:
                st.error("Добавьте арты или нарежьте шоты во вкладке 2.")
            else:
                p_bar = st.progress(0.0)
                stat_box = st.empty()

                def montage_callback(pct, msg):
                    p_bar.progress(pct)
                    stat_box.text(msg)

                with st.spinner("Сборка длинного видеоролика..."):
                    try:
                        if use_art_slideshow:
                            ordered_semantic_paths = None
                            if use_ussr_semantic:
                                stat_box.text("Подбор фото из тематической библиотеки СССР под смысл глав и звука...")
                                from modules.ussr_photo_library import USSRPhotoLibrary
                                ulib_seq = USSRPhotoLibrary()
                                g_cli = None
                                try:
                                    g_cli = GeminiClient(model_name=model_name)
                                except Exception:
                                    g_cli = None
                                ordered_semantic_paths = ulib_seq.build_semantic_photo_sequence(
                                    chapters_dir=pm.chapters_dir,
                                    audio_chapters_dir=pm.audio_dir / "chapters",
                                    slide_duration_sec=float(slide_dur_sec),
                                    gemini_client=g_cli,
                                    get_audio_dur_fn=editor.get_audio_duration,
                                )
                            editor.assemble_art_slideshow_timeline(
                                arts_dir=art_scenes_dir,
                                audio_path=final_audio,
                                output_path=final_video_out,
                                slide_duration_sec=float(slide_dur_sec),
                                bg_image_path=custom_bg_path,
                                sparks_overlay_path=sparks_path_arg,
                                bw_film_style=use_bw_film,
                                ordered_art_paths=ordered_semantic_paths,
                                progress_callback=montage_callback
                            )
                        else:
                            editor.assemble_sleep_lore_timeline(
                                clips_dir=montage_clips_dir,
                                audio_path=final_audio,
                                output_path=final_video_out,
                                anti_content_id_frame=anti_cid_frame,
                                bg_image_path=custom_bg_path,
                                max_clip_dur=clip_max_dur,
                                sparks_overlay_path=sparks_path_arg,
                                progress_callback=montage_callback
                            )
                        st.success("Финал готов!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Ошибка монтажа: {e}")

        if final_video_out.exists():
            st.divider()
            st.markdown(f"### 🎉 Готовое видео ({final_video_out.stat().st_size / (1024*1024):.1f} MB):")
            st.video(str(final_video_out))

    # =========================================================================
    # ВКЛАДКА 5: ОБЛОЖКИ (ЛОР ДЛЯ СНА) И YOUTUBE SEO
    # =========================================================================
    with tab_thumbs:
        st.subheader("🖼️ 5. Обложки и YouTube SEO (подстраивается под сценарий)")
        st.caption("ИИ анализирует сценарий и главы текущего проекта, сам подбирает заголовок, описание с таймкодами, теги, запросы портретов и тексты для 3 фирменных стилей обложек (1280×720).")

        import importlib
        import modules.thumbnail_generator
        importlib.reload(modules.thumbnail_generator)
        from modules.thumbnail_generator import (
            create_sleep_lore_thumb_1_dual,
            create_sleep_lore_thumb_2_quad,
            create_sleep_lore_thumb_3_hero,
            create_ussr_doc_thumb,
        )

        thumbs_out_dir = pm.project_dir / "thumbnails"
        thumbs_out_dir.mkdir(parents=True, exist_ok=True)
        refs_dir = pm.project_dir / "thumbnails" / "sources"
        refs_dir.mkdir(parents=True, exist_ok=True)

        cover_concepts_path = pm.project_dir / "cover_concepts.json"
        seo_json_path = pm.project_dir / "youtube_seo.json"
        seo_txt_path = pm.project_dir / "youtube_seo.txt"

        # Сбрасываем кэш обложек/SEO при переключении на другой проект
        cur_proj_key = str(pm.project_dir.resolve())
        if st.session_state.get("_tab5_active_project") != cur_proj_key:
            st.session_state["_tab5_active_project"] = cur_proj_key
            for k_reset in [
                "lore_cover_concepts", "lore_youtube_seo", "lore_img_search_q",
                "lore_img_search_results", "lt1_w1", "lt1_w2", "lt1_w3",
                "lt2_l1", "lt2_l2", "lt3_txt", "lore_yt_title_preview",
                "lore_seo_title_out", "lore_seo_desc_out", "lore_seo_tags_out"
            ]:
                st.session_state.pop(k_reset, None)

        if "lore_cover_concepts" not in st.session_state and cover_concepts_path.exists():
            try:
                loaded_cc = json.loads(cover_concepts_path.read_text(encoding="utf-8"))
                st.session_state["lore_cover_concepts"] = loaded_cc
                s1 = loaded_cc.get("style1", {})
                s2 = loaded_cc.get("style2", {})
                s3 = loaded_cc.get("style3", {})
                if s1.get("top"): st.session_state["lt1_w1"] = s1["top"]
                if s1.get("mid"): st.session_state["lt1_w2"] = s1["mid"]
                if s1.get("bot"): st.session_state["lt1_w3"] = s1["bot"]
                if s2.get("line1"): st.session_state["lt2_l1"] = s2["line1"]
                if s2.get("line2"): st.session_state["lt2_l2"] = s2["line2"]
                if s3.get("top_text"): st.session_state["lt3_txt"] = s3["top_text"]
                if loaded_cc.get("youtube_title"):
                    st.session_state["lore_yt_title_preview"] = loaded_cc["youtube_title"]
            except Exception:
                pass

        def _collect_project_script_context() -> str:
            parts = []
            outline_p = pm.project_dir / "lore_outline.json"
            if outline_p.exists():
                parts.append(outline_p.read_text(encoding="utf-8"))
            for f_ch in sorted(pm.chapters_dir.glob("chapter_*.txt"))[:12]:
                parts.append(f"=== {f_ch.stem} ===\n{f_ch.read_text(encoding='utf-8')[:600]}")
            if not parts:
                scr = pm.load_script()
                if scr.strip():
                    parts.append(scr[:5000])
            if not parts:
                scr_ss = st.session_state.get("lore_script_area", "").strip()
                if scr_ss:
                    parts.append(scr_ss[:5000])
            if not parts:
                subj = st.session_state.get("lore_subject_input", "").strip()
                if subj and not subj.startswith("Напишите тему"):
                    parts.append(subj)
            return "\n\n".join(parts).strip()

        # -----------------------------------------------------------------
        # БЛОК А: АВТОПОДБОР ЗАГОЛОВКОВ И ЗАПРОСОВ ПО СМЫСЛУ РОЛИКА (GEMINI)
        # -----------------------------------------------------------------
        with st.container(border=True):
            st.markdown("### 🧠 Шаг 1: Смысл ролика → Подписи и идеи портретов (Gemini)")
            st.caption("ИИ прочитает план глав и сценарий этого проекта и сам подберёт тематические надписи на обложку и 4 запроса для поиска портретов персонажей.")

            c_ai_btn, c_ai_yt = st.columns([1.2, 2])
            with c_ai_btn:
                if st.button("✨ Подобрать под смысл ролика", type="primary", use_container_width=True, key="btn_lore_ai_cover"):
                    context_txt = _collect_project_script_context()
                    if not context_txt.strip():
                        st.warning("Сначала составьте план или сгенерируйте главы во вкладке 1.")
                    else:
                        with st.spinner("Анализ сюжета ролика и подбор упаковки..."):
                            try:
                                import importlib
                                import modules.lore_script_generator
                                importlib.reload(modules.lore_script_generator)
                                client = GeminiClient(model_name=model_name)
                                lore_gen = modules.lore_script_generator.LoreScriptGenerator(client)
                                concepts = lore_gen.suggest_cover_concepts(context_txt)
                                st.session_state["lore_cover_concepts"] = concepts
                                cover_concepts_path.write_text(json.dumps(concepts, ensure_ascii=False, indent=2), encoding="utf-8")
                                s1 = concepts.get("style1", {})
                                s2 = concepts.get("style2", {})
                                s3 = concepts.get("style3", {})
                                if s1.get("top"):
                                    st.session_state["lt1_w1"] = s1["top"]
                                if s1.get("mid"):
                                    st.session_state["lt1_w2"] = s1["mid"]
                                if s1.get("bot"):
                                    st.session_state["lt1_w3"] = s1["bot"]
                                if s2.get("line1"):
                                    st.session_state["lt2_l1"] = s2["line1"]
                                if s2.get("line2"):
                                    st.session_state["lt2_l2"] = s2["line2"]
                                if s3.get("top_text"):
                                    st.session_state["lt3_txt"] = s3["top_text"]
                                if concepts.get("youtube_title"):
                                    st.session_state["lore_yt_title_preview"] = concepts["youtube_title"]
                                st.success("Подписи и запросы портретов обновлены под ваш ролик!")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Ошибка Gemini: {e}")

            concepts_saved = st.session_state.get("lore_cover_concepts", {})
            with c_ai_yt:
                yt_title_val = concepts_saved.get("youtube_title", "")
                if yt_title_val:
                    st.text_input("🎬 Рекомендуемое название для YouTube:", value=yt_title_val, key="lore_yt_title_preview")

        # -----------------------------------------------------------------
        # БЛОК А2: ОПИСАНИЕ И ТЕГИ ДЛЯ YOUTUBE ПО СЦЕНАРИЮ (GEMINI)
        # -----------------------------------------------------------------
        with st.container(border=True):
            st.markdown("### 📝 Описание, таймкоды и теги для YouTube (по сценарию)")
            st.caption("ИИ проанализирует готовые главы/план и составит SEO-описание с точными таймкодами (если главы уже озвучены) и теги до 500 символов.")

            seo_json_path = pm.project_dir / "youtube_seo.json"
            seo_txt_path = pm.project_dir / "youtube_seo.txt"
            if "lore_youtube_seo" not in st.session_state and seo_json_path.exists():
                try:
                    loaded_seo = json.loads(seo_json_path.read_text(encoding="utf-8"))
                    st.session_state["lore_youtube_seo"] = loaded_seo
                    st.session_state["lore_seo_title_out"] = loaded_seo.get("title", "")
                    st.session_state["lore_seo_desc_out"] = loaded_seo.get("description", "")
                    st.session_state["lore_seo_tags_out"] = loaded_seo.get("tags", "")
                except Exception:
                    pass

            if st.button("✨ Сгенерировать описание и теги по сценарию", use_container_width=True, key="btn_lore_yt_seo"):
                outline_p = pm.project_dir / "lore_outline.json"
                outline_list = []
                if outline_p.exists():
                    try:
                        outline_list = json.loads(outline_p.read_text(encoding="utf-8"))
                    except Exception:
                        outline_list = []

                ch_txts = sorted(pm.chapters_dir.glob("chapter_*.txt"))
                parts_ctx = []
                if outline_list:
                    parts_ctx.append(json.dumps(outline_list, ensure_ascii=False, indent=2))
                for f_ch in ch_txts[:12]:
                    parts_ctx.append(f"=== {f_ch.stem} ===\n{f_ch.read_text(encoding='utf-8')[:600]}")
                full_ctx = "\n\n".join(parts_ctx).strip() or _collect_project_script_context()

                if not full_ctx.strip():
                    st.warning("Сначала составьте план или сгенерируйте главы во вкладке 1.")
                else:
                    # Считаем реальные таймкоды, если есть озвученные главы
                    chapter_timings = []
                    ch_audio_dir = pm.audio_dir / "chapters"
                    if outline_list and ch_audio_dir.exists():
                        ed = VideoEditor()
                        cur_sec = 0.0
                        for c_i, c_item in enumerate(outline_list):
                            c_num = c_item.get("chapter_number", c_i + 1)
                            c_mp3 = ch_audio_dir / f"chapter_{c_num:02d}.mp3"
                            if c_mp3.exists():
                                total_s = int(cur_sec)
                                hh, rem = divmod(total_s, 3600)
                                mm, ss = divmod(rem, 60)
                                t_str = f"{hh}:{mm:02d}:{ss:02d}" if hh > 0 else f"{mm:02d}:{ss:02d}"
                                chapter_timings.append({"time": t_str, "title": c_item.get("title", f"Глава {c_num}")})
                                cur_sec += ed.get_audio_duration(c_mp3)

                    with st.spinner("Генерация SEO-описания и тегов для YouTube..."):
                        try:
                            import importlib
                            import modules.lore_script_generator
                            importlib.reload(modules.lore_script_generator)
                            client = GeminiClient(model_name=model_name)
                            lore_gen_seo = modules.lore_script_generator.LoreScriptGenerator(client)
                            seo_data = lore_gen_seo.generate_youtube_seo(full_ctx, chapter_timings=chapter_timings or None)
                            st.session_state["lore_youtube_seo"] = seo_data
                            st.session_state["lore_seo_title_out"] = seo_data.get("title", "")
                            st.session_state["lore_seo_desc_out"] = seo_data.get("description", "")
                            st.session_state["lore_seo_tags_out"] = seo_data.get("tags", "")
                            seo_json_path.write_text(json.dumps(seo_data, ensure_ascii=False, indent=2), encoding="utf-8")
                            seo_txt_path.write_text(
                                f"ЗАГОЛОВОК:\n{seo_data.get('title', '')}\n\n"
                                f"ОПИСАНИЕ:\n{seo_data.get('description', '')}\n\n"
                                f"ТЕГИ:\n{seo_data.get('tags', '')}\n",
                                encoding="utf-8"
                            )
                            st.success("Описание и теги готовы и сохранены в youtube_seo.txt!")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Ошибка генерации SEO: {e}")

            seo_saved = st.session_state.get("lore_youtube_seo")
            if seo_saved:
                st.text_input("📌 Заголовок YouTube:", value=seo_saved.get("title", ""), key="lore_seo_title_out")
                st.text_area("📄 Описание к ролику (скопируйте в YouTube Studio):", value=seo_saved.get("description", ""), height=220, key="lore_seo_desc_out")
                tags_val = seo_saved.get("tags", "")
                st.text_area(f"🏷️ Теги ({len(tags_val)} / 500 символов):", value=tags_val, height=90, key="lore_seo_tags_out")

        # -----------------------------------------------------------------
        # БЛОК Б: ПОИСК КРУТЫХ ПОРТРЕТОВ ПЕРСОНАЖЕЙ И АРТОВ В СЕТИ
        # -----------------------------------------------------------------
        with st.expander("🔍 Найти крутые портреты персонажей / эпичный арт для обложки (Bing / Yandex)", expanded=True):
            ctx_low = (_collect_project_script_context() + " " + pm.project_dir.name).lower()
            is_hp_proj = any(w in ctx_low for w in ["поттер", "хогвартс", "дамблдор", "снегг", "азкабан", "слизерин", "волан", "hp_"])
            is_sw_proj = any(w in ctx_low for w in ["звёздн", "звездн", "ситх", "джеда", "вейдер", "палпатин", "реван", "татуин", "корусант", "траун", "sw_", "star_wars"])
            fallback_queries = (
                [
                    "Hogwarts castle night fantasy art",
                    "Albus Dumbledore close up portrait",
                    "Severus Snape close up portrait",
                    "Voldemort Harry Potter dark fantasy portrait",
                ]
                if is_hp_proj
                else (
                    [
                        "Darth Vader Mustafar close up portrait",
                        "Obi-Wan Kenobi Tatooine close up portrait",
                        "Darth Revan Old Republic fantasy portrait",
                        "Grand Admiral Thrawn Star Wars portrait",
                    ]
                    if is_sw_proj
                    else [
                        "Morgoth Melkor dark lord Tolkien art portrait",
                        "Rings of Power Sauron Annatar close up portrait",
                        "Rings of Power Galadriel close up portrait",
                        "Rings of Power Elrond close up portrait",
                    ]
                )
            )
            default_queries = concepts_saved.get("image_queries") or fallback_queries

            st.caption("Нажмите на любой запрос от ИИ (или введите свой) — найденные портреты можно в 1 клик сохранить для обложки:")
            q_btn_cols = st.columns(len(default_queries))
            for qi, q_str in enumerate(default_queries):
                with q_btn_cols[qi]:
                    if st.button(f"🔎 {q_str[:28]}...", key=f"lore_qbtn_{qi}", use_container_width=True):
                        st.session_state["lore_img_search_q"] = q_str
                        st.session_state["lore_trigger_img_search"] = True

            c_srch1, c_srch2, c_srch3 = st.columns([2.5, 1, 1.2])
            with c_srch1:
                search_q = st.text_input(
                    "Поисковый запрос (лучше на английском с 'portrait' / 'close up'):",
                    value=st.session_state.get("lore_img_search_q", default_queries[0]),
                    key="lore_img_search_input"
                )
            with c_srch2:
                st.write("")
                st.write("")
                do_search = st.button("🔍 Найти фото", use_container_width=True, key="lore_btn_do_img_search")
            with c_srch3:
                st.write("")
                st.write("")
                do_auto_4 = st.button("⚡ Скачать топ-4 по темам", use_container_width=True, key="lore_btn_auto4_portraits", help="Автоматически найдет и скачает по 1 лучшему портрету для каждого из 4 запросов выше.")

            from modules.web_image_search import WebImageSearcher
            if do_auto_4:
                searcher = WebImageSearcher()
                saved_cnt = 0
                with st.spinner("Поиск и загрузка 4 лучших портретов персонажей..."):
                    for qi, q_str in enumerate(default_queries[:4]):
                        hits = searcher.search(q_str, engine="bing", limit=5)
                        for h in hits:
                            try:
                                safe_slug = "".join(c if c.isalnum() else "_" for c in q_str[:22]).strip("_").lower()
                                dest = refs_dir / f"portrait_{qi+1}_{safe_slug}.jpg"
                                searcher.download_image(h["image_url"], dest, thumb_url=h.get("thumb_url"))
                                saved_cnt += 1
                                break
                            except Exception:
                                continue
                if saved_cnt > 0:
                    st.success(f"Скачано {saved_cnt} крутых портретов в `thumbnails/sources/`!")
                    st.rerun()
                else:
                    st.warning("Не удалось автоматически скачать портреты — попробуйте поиск вручную ниже.")

            if do_search or st.session_state.pop("lore_trigger_img_search", False):
                searcher = WebImageSearcher()
                with st.spinner(f"Поиск «{search_q}»..."):
                    st.session_state["lore_img_search_results"] = searcher.search(search_q, engine="all", limit=8)

            found_imgs = st.session_state.get("lore_img_search_results", [])
            if found_imgs:
                g_cols = st.columns(4)
                for idx_f, item in enumerate(found_imgs[:8]):
                    with g_cols[idx_f % 4]:
                        preview_u = item.get("thumb_url") or item.get("image_url")
                        st.image(preview_u, use_container_width=True)
                        if st.button("📌 Взять для обложки", key=f"lore_take_img_{idx_f}", use_container_width=True):
                            try:
                                searcher = WebImageSearcher()
                                dest = refs_dir / f"web_portrait_{idx_f+1}_{abs(hash(item['image_url'])) % 10000}.jpg"
                                searcher.download_image(item["image_url"], dest, thumb_url=item.get("thumb_url"))
                                st.success(f"Сохранено: {dest.name}")
                                st.rerun()
                            except Exception as e:
                                st.error(f"Ошибка загрузки: {e}")

        # -----------------------------------------------------------------
        # БЛОК Б2: ГЕНЕРАЦИЯ ПОРТРЕТОВ 2 ГЛАВНЫХ ГЕРОЕВ ТОЛЬКО ДЛЯ ОБЛОЖКИ
        # -----------------------------------------------------------------
        with st.expander("🎨 Сгенерировать портреты 2 главных героев (AI — только для обложки)", expanded=False):
            st.caption("ИИ подберёт 2 главных персонажей из вашего сценария и сгенерирует для них эпичные портреты в `thumbnails/sources/` (работает через Fooocus/SD WebUI на RTX 4060 Ti, бесплатный `HF_TOKEN` в `.env` или платный Gemini Image ключ).")
            if st.button("🧠 Подобрать промпты 2 героев из сценария", key="lore_btn_gen_hero_prompts"):
                ctx_h = _collect_project_script_context()
                if not ctx_h.strip():
                    st.warning("Сначала составьте план или сгенерируйте сценарий во вкладке 1.")
                else:
                    with st.spinner("Подбор 2 главных героев и промптов..."):
                        try:
                            import importlib
                            import modules.lore_script_generator
                            importlib.reload(modules.lore_script_generator)
                            hp_gen = modules.lore_script_generator.LoreScriptGenerator(GeminiClient(model_name=model_name))
                            h_data = hp_gen.suggest_dual_hero_prompts(ctx_h)
                            st.session_state["lore_hero1_name"] = h_data.get("hero1_name", "Герой 1")
                            st.session_state["lore_hero1_prompt"] = h_data.get("hero1_prompt", "")
                            st.session_state["lore_hero2_name"] = h_data.get("hero2_name", "Герой 2")
                            st.session_state["lore_hero2_prompt"] = h_data.get("hero2_prompt", "")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Ошибка подбора героев: {e}")

            ch_1, ch_2 = st.columns(2)
            with ch_1:
                h1_name = st.session_state.get("lore_hero1_name", "Герой 1 (левый)")
                h1_prompt = st.text_area(
                    f"Промпт — {h1_name}:",
                    value=st.session_state.get("lore_hero1_prompt", "Epic cinematic close-up fantasy portrait of a noble elven king in dark emerald and gold robes, dramatic rim lighting, dark moody background, photorealistic film still, no text"),
                    height=95,
                    key="lore_hero1_prompt"
                )
                st.caption("📋 Копировать для чата Gemini:")
                st.code(h1_prompt, language=None)
            with ch_2:
                h2_name = st.session_state.get("lore_hero2_name", "Герой 2 (правый)")
                h2_prompt = st.text_area(
                    f"Промпт — {h2_name}:",
                    value=st.session_state.get("lore_hero2_prompt", "Epic cinematic close-up fantasy portrait of a dark armored lord with glowing amber eyes, dramatic firelight shadows, dark moody background, photorealistic film still, no text"),
                    height=95,
                    key="lore_hero2_prompt"
                )
                st.caption("📋 Копировать для чата Gemini:")
                st.code(h2_prompt, language=None)

            if st.button("✨ Сгенерировать портреты 2 героев для обложки", type="primary", use_container_width=True, key="lore_btn_generate_2_heroes"):
                with st.spinner("Генерация портретов 2 главных героев..."):
                    try:
                        import importlib
                        import modules.image_generator
                        importlib.reload(modules.image_generator)
                        ig = modules.image_generator.ImageGenerator()
                        p1_out = refs_dir / "ai_hero_1.png"
                        p2_out = refs_dir / "ai_hero_2.png"
                        _, src1 = ig.generate_hero_portrait(h1_prompt, p1_out)
                        _, src2 = ig.generate_hero_portrait(h2_prompt, p2_out)
                        st.session_state["lt1_left_path"] = str(p1_out)
                        st.session_state["lt1_right_path"] = str(p2_out)
                        st.success(f"Оба портрета сгенерированы ({src1}) и подставлены в Стиль 1!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Ошибка генерации: {e}")

        # Собираем все доступные исходные кадры: загруженные/найденные + стоп-кадры из нарезки фильмов
        uploaded_imgs = st.file_uploader(
            "Или загрузите свои портреты персонажей / арт-кадры (.jpg / .png / .webp):",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="lore_thumb_uploader"
        )
        if uploaded_imgs:
            new_cnt = 0
            for uf in uploaded_imgs:
                dest_u = refs_dir / uf.name
                raw_u = uf.getvalue()
                if not (dest_u.exists() and dest_u.stat().st_size == len(raw_u)):
                    dest_u.write_bytes(raw_u)
                    new_cnt += 1
            if new_cnt > 0:
                st.success(f"Загружено {new_cnt} новых исходников в `thumbnails/sources/`")

        source_files = sorted(
            [f for f in refs_dir.iterdir() if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")],
            key=lambda x: x.stat().st_mtime,
            reverse=True
        )
        clip_thumbs = []
        thumb_dirs_to_scan = [pm.clips_dir / "thumbs"]
        if is_hp_proj:
            thumb_dirs_to_scan.append(config.BASE_DIR / "clips_library" / "harry_potter" / "thumbs")
        elif is_sw_proj:
            thumb_dirs_to_scan.append(config.BASE_DIR / "clips_library" / "star_wars" / "thumbs")
        else:
            thumb_dirs_to_scan.append(config.BASE_DIR / "clips_library" / "lotr" / "thumbs")
        for td in thumb_dirs_to_scan:
            if td.exists():
                clip_thumbs.extend(sorted(td.glob("*.jpg"))[:60])
        all_candidates = source_files + clip_thumbs

        if not all_candidates:
            st.info("Загрузите 1–4 портрета персонажей выше (или нарежьте фильм во вкладке 2), чтобы собрать обложки.")
        else:
            cand_paths = [str(f) for f in all_candidates]
            cand_label_map = {
                str(f): f"{'📌 ' if f.parent == refs_dir else '🎬 '}{f.name}"
                for f in all_candidates
            }

            thumb_style = st.radio(
                "Выберите стиль обложки:",
                [
                    "👑 Стиль 1: 2 Персонажа + «ЛОР для СНА» (Золотая антиква по центру)",
                    "🔥 Стиль 2: 4 Портрета с рваными швами + 2 строки заголовка",
                    "🎬 Стиль 3: 1 Крупный кадр + Красный заголовок сверху («2 ЧАСА» / «100 ФАКТОВ»)",
                    "🎖️ Стиль 4: СССР Документалка (Ч/Б фото + жёлто-белый заголовок + стрелка)"
                ],
                key="lore_thumb_style_radio"
            )

            if thumb_style.startswith("👑"):
                c_t1, c_t2 = st.columns(2)
                with c_t1:
                    path_l = st.selectbox("Левый персонаж:", cand_paths, index=0, format_func=lambda p: cand_label_map.get(p, p), key="lt1_left_path")
                    st.image(path_l, width=260)
                with c_t2:
                    path_r = st.selectbox("Правый персонаж:", cand_paths, index=min(1, len(cand_paths)-1), format_func=lambda p: cand_label_map.get(p, p), key="lt1_right_path")
                    st.image(path_r, width=260)

                c_w1, c_w2, c_w3 = st.columns(3)
                with c_w1:
                    w_top = st.text_input("Верхнее слово:", value="ЛОР", key="lt1_w1")
                with c_w2:
                    w_mid = st.text_input("Среднее слово:", value="для", key="lt1_w2")
                with c_w3:
                    w_bot = st.text_input("Нижнее слово:", value="СНА", key="lt1_w3")

                if st.button("✨ Сгенерировать обложку (Стиль 1)", type="primary", use_container_width=True):
                    out_p = thumbs_out_dir / "cover_lore_style1_dual.jpg"
                    create_sleep_lore_thumb_1_dual(
                        path_l,
                        path_r,
                        str(out_p),
                        top_word=w_top,
                        mid_word=w_mid,
                        bot_word=w_bot,
                    )
                    st.success("Обложка создана!")
                    st.rerun()

            elif thumb_style.startswith("🔥"):
                q_cols = st.columns(4)
                chosen_quad = []
                for qi in range(4):
                    with q_cols[qi]:
                        q_path = st.selectbox(
                            f"Кадр #{qi+1}:",
                            cand_paths,
                            index=min(qi, len(cand_paths) - 1),
                            format_func=lambda p: cand_label_map.get(p, p),
                            key=f"lt2_q_path_{qi}"
                        )
                        st.image(q_path, use_container_width=True)
                        chosen_quad.append(q_path)

                c_q1, c_q2 = st.columns(2)
                with c_q1:
                    q_l1 = st.text_input("Верхняя белая строка:", value="ПОЛНАЯ ИСТОРИЯ", key="lt2_l1")
                with c_q2:
                    q_l2 = st.text_input("Нижняя красная строка:", value="ТАЙНЫ ВСЕЛЕННОЙ", key="lt2_l2")

                if st.button("✨ Сгенерировать обложку (Стиль 2)", type="primary", use_container_width=True):
                    out_p = thumbs_out_dir / "cover_lore_style2_quad.jpg"
                    create_sleep_lore_thumb_2_quad(chosen_quad, str(out_p), line1_text=q_l1, line2_text=q_l2)
                    st.success("Обложка создана!")
                    st.rerun()

            elif thumb_style.startswith("🎬"):
                path_h = st.selectbox("Главный кадр / персонаж:", cand_paths, index=0, format_func=lambda p: cand_label_map.get(p, p), key="lt3_hero_path")
                st.image(path_h, width=360)
                hero_txt = st.text_input("Крупный заголовок сверху:", value="2 ЧАСА", key="lt3_txt")

                if st.button("✨ Сгенерировать обложку (Стиль 3)", type="primary", use_container_width=True):
                    out_p = thumbs_out_dir / "cover_lore_style3_hero.jpg"
                    create_sleep_lore_thumb_3_hero(path_h, str(out_p), top_text=hero_txt)
                    st.success("Обложка создана!")
                    st.rerun()

            else:
                path_u = st.selectbox("Архивное фото слева:", cand_paths, index=0, format_func=lambda p: cand_label_map.get(p, p), key="lt4_ussr_path")
                st.image(path_u, width=360)
                cu1, cu2 = st.columns(2)
                with cu1:
                    u_yel = st.text_area("Жёлтый текст (крюк/цитата):", value="«ОНИ НЕ ПРАВИЛЬНО\nУСЛЫШАЛИ ПРИКАЗ!»", height=90, key="lt4_yel")
                with cu2:
                    u_wht = st.text_area("Белый текст (интрига):", value="КАК ОДНА ОШИБКА\nСПАСЛА ФРОНТ?", height=90, key="lt4_wht")
                cu3, cu4 = st.columns(2)
                with cu3:
                    u_ban = st.text_input("Красная плашка внизу (опционально):", value="", key="lt4_ban")
                with cu4:
                    u_arr = st.selectbox("Акцент на фото:", ["arrow", "circle", "none"], format_func=lambda x: {"arrow": "🔴 Красная стрелка", "circle": "⭕ Красный круг", "none": "Без стрелки"}[x], key="lt4_arr")

                if st.button("✨ Сгенерировать обложку (Стиль 4 • СССР)", type="primary", use_container_width=True):
                    out_p = thumbs_out_dir / "cover_ussr_doc_style4.jpg"
                    create_ussr_doc_thumb(path_u, str(out_p), yellow_text=u_yel, white_text=u_wht, red_banner=u_ban, arrow_mode=u_arr)
                    st.success("Обложка СССР создана!")
                    st.rerun()

        # Галерея готовых обложек проекта
        ready_covers = sorted(thumbs_out_dir.glob("*.jpg"))
        if ready_covers:
            st.divider()
            st.markdown("### 🎉 Готовые обложки (1280×720):")
            for cv_file in ready_covers:
                st.image(str(cv_file), caption=cv_file.name, use_container_width=True)
                with open(cv_file, "rb") as f:
                    st.download_button(
                        f"⬇️ Скачать {cv_file.name}",
                        data=f.read(),
                        file_name=cv_file.name,
                        mime="image/jpeg",
                        key=f"dl_lore_cov_{cv_file.name}"
                    )

    # =========================================================================
    # ВКЛАДКА 6: SHORTS-ТИЗЕР ДЛЯ ПЕРЕЛИВА НА ДЛИННОЕ ВИДЕО
    # =========================================================================
    with tab_shorts:
        st.subheader("📱 6. Генератор YouTube Shorts (9:16 • Завлечение на длинное видео)")
        st.caption("Создаёт 25–35-секундный вертикальный тизер: «Не можешь уснуть? Послушай эту усыпляющую историю...» с бархатным голосом, субтитрами и призывом смотреть полное видео.")

        shorts_json_path = pm.project_dir / "shorts_teaser.json"
        cur_proj_sh_key = str(pm.project_dir.resolve())
        if st.session_state.get("_tab6_active_project") != cur_proj_sh_key:
            st.session_state["_tab6_active_project"] = cur_proj_sh_key
            for k_sh in ["lore_shorts_data", "sh_title_inp", "sh_top_inp", "sh_bot_inp", "sh_text_inp"]:
                st.session_state.pop(k_sh, None)

        if "lore_shorts_data" not in st.session_state and shorts_json_path.exists():
            try:
                loaded_sh = json.loads(shorts_json_path.read_text(encoding="utf-8"))
                st.session_state["lore_shorts_data"] = loaded_sh
                st.session_state["sh_title_inp"] = loaded_sh.get("shorts_title", "")
                st.session_state["sh_top_inp"] = loaded_sh.get("top_caption", "НЕ МОЖЕШЬ УСНУТЬ?")
                st.session_state["sh_bot_inp"] = loaded_sh.get("bottom_cta", "ПОЛНАЯ ИСТОРИЯ НА КАНАЛЕ ↓")
                st.session_state["sh_text_inp"] = loaded_sh.get("script_text", "")
            except Exception:
                pass

        if st.button("✨ Придумать текст Shorts по сценарию проекта", type="primary", use_container_width=True, key="btn_gen_shorts_text"):
            ctx = _collect_project_script_context()
            if not ctx.strip():
                st.warning("Сначала составьте план или напишите главы во вкладке 1.")
            else:
                with st.spinner("Генерация цепляющего Shorts-крюка через Gemini..."):
                    try:
                        import importlib
                        import modules.lore_script_generator
                        importlib.reload(modules.lore_script_generator)
                        client = GeminiClient(model_name=model_name)
                        s_data = modules.lore_script_generator.LoreScriptGenerator(client).generate_shorts_teaser(ctx)
                        st.session_state["lore_shorts_data"] = s_data
                        st.session_state["sh_title_inp"] = s_data.get("shorts_title", "")
                        st.session_state["sh_top_inp"] = s_data.get("top_caption", "НЕ МОЖЕШЬ УСНУТЬ?")
                        st.session_state["sh_bot_inp"] = s_data.get("bottom_cta", "ПОЛНАЯ ИСТОРИЯ НА КАНАЛЕ ↓")
                        st.session_state["sh_text_inp"] = s_data.get("script_text", "")
                        shorts_json_path.write_text(json.dumps(s_data, ensure_ascii=False, indent=2), encoding="utf-8")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Ошибка генерации Shorts: {e}")

        s_saved = st.session_state.get("lore_shorts_data") or {
            "shorts_title": "Не можешь уснуть? Послушай эту усыпляющую историю #shorts",
            "top_caption": "НЕ МОЖЕШЬ УСНУТЬ?",
            "bottom_cta": "ПОЛНАЯ ИСТОРИЯ НА КАНАЛЕ ↓",
            "script_text": "Не можешь уснуть посреди ночи? Послушай эту усыпляющую историю, которая перенесёт тебя далеко от дневных тревог. Полный полуторачасовой выпуск уже ждёт тебя на канале — включай перед сном, он успокоит мысли, и ты спокойно уснёшь. Переходи по ссылке прямо здесь."
        }

        sh_title = st.text_input("📌 Название для публикации Shorts:", value=s_saved.get("shorts_title", ""), key="sh_title_inp")
        c_sh1, c_sh2 = st.columns(2)
        with c_sh1:
            sh_top = st.text_input("Верхняя плашка (крюк):", value=s_saved.get("top_caption", "НЕ МОЖЕШЬ УСНУТЬ?"), key="sh_top_inp")
        with c_sh2:
            sh_bot = st.text_input("Нижняя плашка (призыв):", value=s_saved.get("bottom_cta", "ПОЛНАЯ ИСТОРИЯ НА КАНАЛЕ ↓"), key="sh_bot_inp")

        sh_text = st.text_area("🎙️ Текст диктора для Shorts (60–85 слов):", value=s_saved.get("script_text", ""), height=130, key="sh_text_inp")

        c_sh_opt1, c_sh_opt2 = st.columns(2)
        with c_sh_opt1:
            sh_clips_src = st.selectbox(
                "Откуда брать видеошоты для Shorts:",
                [
                    "📂 Клипы текущего проекта (clips/)",
                    "💍 Библиотека: Властелин Колец (clips_library/lotr/)",
                    "⚡ Библиотека: Гарри Поттер (clips_library/harry_potter/)",
                    "🌌 Библиотека: Звёздные Войны (clips_library/star_wars/)",
                ],
                key="sh_clips_src_sel"
            )
        with c_sh_opt2:
            sh_use_ambient = st.checkbox("🔥 Добавить тихий эмбиент костра (10%)", value=False, key="sh_amb_chk")

        if sh_clips_src.startswith("💍"):
            sh_clips_dir = config.BASE_DIR / "clips_library" / "lotr"
        elif sh_clips_src.startswith("⚡"):
            sh_clips_dir = config.BASE_DIR / "clips_library" / "harry_potter"
        elif sh_clips_src.startswith("🌌"):
            sh_clips_dir = config.BASE_DIR / "clips_library" / "star_wars"
        else:
            sh_clips_dir = pm.clips_dir

        sh_out_mp4 = pm.project_dir / "sleep_lore_shorts.mp4"

        if st.button("🚀 Озвучить и собрать Shorts (1080×1920)", type="primary", use_container_width=True, key="btn_build_shorts"):
            if not sh_text.strip():
                st.error("Введите текст для Shorts.")
            elif not sh_clips_dir.exists() or not any(sh_clips_dir.glob("*.mp4")):
                st.error(f"В папке {sh_clips_dir} нет видеоклипов.")
            else:
                sh_prog = st.progress(0.0)
                sh_stat = st.empty()
                try:
                    import importlib
                    import modules.voicestudio_client
                    import modules.video_editor
                    importlib.reload(modules.voicestudio_client)
                    importlib.reload(modules.video_editor)

                    sh_voice_wav = pm.audio_dir / "shorts_voice.wav"
                    sh_master_mp3 = pm.audio_dir / "shorts_master.mp3"
                    sh_voice_wav.parent.mkdir(parents=True, exist_ok=True)

                    vs_c = modules.voicestudio_client.VoiceStudioClient()
                    sh_stat.text("Озвучка Shorts голосом...")
                    sh_prog.progress(0.15)
                    if vs_c.is_running():
                        vs_voices = vs_c.list_available_voices()
                        v_id = "narrator_whisper_baritone"
                        for v_it in vs_voices:
                            if "whisper" in v_it["name"].lower():
                                v_id = v_it["id"]
                                break
                        vs_c.synthesize_to_file(sh_text, sh_voice_wav, voice_sample_name=v_id, language="ru", speed=0.98, num_step=16, denoise=False, resume_cache=False)
                    else:
                        TTSSynthesizer(voice="ru-RU-DmitryNeural", rate="-5%").synthesize_to_file(sh_text, sh_voice_wav)

                    final_sh_audio = sh_voice_wav
                    if sh_use_ambient:
                        sh_stat.text("Наложение уютного эмбиента костра...")
                        sh_prog.progress(0.35)
                        mix = AmbientMixer()
                        amb_p = mix.ensure_preset_exists("campfire")
                        if not (amb_p and amb_p.exists()):
                            amb_list = [a for a in mix.list_available_ambients() if a.get("exists") and a.get("path")]
                            amb_p = Path(amb_list[0]["path"]) if amb_list else None
                        if amb_p and amb_p.exists():
                            mix.mix_voice_and_ambient(sh_voice_wav, amb_p, sh_master_mp3, ambient_volume=0.10, voice_volume=1.0)
                            final_sh_audio = sh_master_mp3

                    ed = modules.video_editor.VideoEditor()
                    ed.assemble_sleep_shorts(
                        clips_dir=sh_clips_dir,
                        audio_path=final_sh_audio,
                        output_path=sh_out_mp4,
                        top_caption=sh_top,
                        bottom_cta=sh_bot,
                        script_text=sh_text,
                        progress_callback=lambda p, m: (sh_prog.progress(0.4 + 0.6 * p), sh_stat.text(m))
                    )
                    shorts_json_path.write_text(json.dumps({
                        "shorts_title": sh_title,
                        "top_caption": sh_top,
                        "bottom_cta": sh_bot,
                        "script_text": sh_text,
                    }, ensure_ascii=False, indent=2), encoding="utf-8")
                    st.success("Shorts успешно собран!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Ошибка сборки Shorts: {e}")

        if sh_out_mp4.exists():
            st.divider()
            st.markdown(f"### 🎉 Готовый Shorts ({sh_out_mp4.stat().st_size / (1024*1024):.1f} MB):")
            st.video(str(sh_out_mp4))
            with open(sh_out_mp4, "rb") as f:
                st.download_button("⬇️ Скачать Shorts (.mp4)", data=f.read(), file_name=f"{pm.project_dir.name}_shorts.mp4", mime="video/mp4", key="dl_sleep_shorts")

    # =========================================================================
    # ВКЛАДКА 7: ФАЙЛЫ
    # =========================================================================
    with tab_files:
        st.subheader("📂 7. Файлы и библиотека проекта")
        all_p_files = list(pm.project_dir.rglob("*"))
        table_data = []
        for f in all_p_files:
            if f.is_file():
                table_data.append({
                    "Файл": f.relative_to(pm.project_dir).as_posix(),
                    "Размер (КБ)": round(f.stat().st_size / 1024, 1)
                })
        st.dataframe(table_data, use_container_width=True)
