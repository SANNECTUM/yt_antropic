import hashlib
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import numpy as np
from PIL import Image

import config


USSR_CATEGORIES: Dict[str, Dict[str, object]] = {
    "stalin": {
        "title": "Иосиф Сталин, Кремль, руководство СССР",
        "keywords": ["сталин", "кремль", "ставка", "политбюро", "вождь", "генералиссимус"],
        "queries": [
            "Иосиф Сталин архивное фото портрет",
            "Сталин на совещании в Кремле архивное фото",
            "Сталин военная форма 1943 архивное фото",
        ],
    },
    "lenin": {
        "title": "Владимир Ленин, революция, Смольный",
        "keywords": ["ленин", "революция", "смольный", "большевики", "1917", "ильич"],
        "queries": [
            "Владимир Ленин архивное фото портрет",
            "Ленин выступает с трибуны архивное фото",
            "Петроград 1917 революция архивное фото",
        ],
    },
    "dzerzhinsky": {
        "title": "Феликс Дзержинский, ВЧК, ОГПУ",
        "keywords": ["дзержинский", "вчк", "огпу", "чекист", "лубянка", "феликс"],
        "queries": [
            "Феликс Дзержинский архивное фото портрет",
            "ВЧК ОГПУ чекисты 1920е архивное фото",
        ],
    },
    "beria": {
        "title": "Лаврентий Берия, НКВД, спецслужбы",
        "keywords": ["берия", "нквд", "кгб", "контрразведка", "допрос", "архив"],
        "queries": [
            "Лаврентий Берия архивное фото портрет",
            "советская контрразведка офицеры НКВД архивное фото",
        ],
    },
    "smersh_war": {
        "title": "Красная Армия, СМЕРШ, фронт, танки, сапёры",
        "keywords": ["смерш", "сапер", "солдат", "окоп", "танк", "фронт", "красная армия", "разведчик", "снайпер", "дивизия", "полк"],
        "queries": [
            "советские солдаты в окопах ВОВ архивное фото",
            "советские танки Т-34 наступление ВОВ архивное фото",
            "советские саперы разминирование ВОВ архивное фото",
            "советские разведчики лес зима ВОВ архивное фото",
            "советская артиллерия фронт 1943 архивное фото",
        ],
    },
    "germany_ww2": {
        "title": "Вермахт, немецкие бункеры, штабы и техника",
        "keywords": ["гитлер", "вермахт", "немец", "бункер", "штаб", "вервольф", "силезия", "тигр", "люфтваффе", "абвер", "эсэс"],
        "queries": [
            "немецкие танки на восточном фронте архивное фото",
            "немецкий бункер укрепления 1944 архивное фото",
            "немецкие солдаты зима 1942 архивное фото",
            "немецкий военный аэродром самолеты ВОВ архивное фото",
        ],
    },
    "moscow_ussr": {
        "title": "Москва, Кремль, города, заводы и метро СССР",
        "keywords": ["москва", "ленинград", "город", "завод", "метро", "улица", "здание", "гост", "стройка"],
        "queries": [
            "Москва 1940е 1950е годы архивное фото",
            "советский завод цех рабочие СССР старое фото",
            "станция метро Москва СССР 1950е архивное фото",
        ],
    },
    "soviet_people": {
        "title": "Советский народ, учёные, врачи, инженеры, быт",
        "keywords": ["ученый", "биолог", "химик", "инженер", "врач", "лесник", "деревня", "народ", "лаборатория", "семья"],
        "queries": [
            "советские ученые в лаборатории СССР архивное фото",
            "жизнь в СССР 1950е 1960е люди архивное фото",
            "советские врачи госпиталь ВОВ архивное фото",
            "советские инженеры конструкторы чертежи архивное фото",
        ],
    },
    "arctic_sea": {
        "title": "Арктика, полярники, северные конвои, корабли",
        "keywords": ["арктика", "поляр", "море", "лед", "корабль", "судно", "подлодк", "конвой", "север", "новая земля"],
        "queries": [
            "советский ледокол Арктика 1940е архивное фото",
            "северные конвои корабли ВОВ архивное фото",
            "советские полярники экспедиция Арктика архивное фото",
        ],
    },
}


class USSRPhotoLibrary:
    """Тематическая библиотека проверенных фото СССР с привязкой к смыслу глав."""

    def __init__(self, base_dir: Optional[Path] = None):
        self.root = base_dir or (config.BASE_DIR / "ussr_photo_library")
        self.root.mkdir(parents=True, exist_ok=True)
        for cat in USSR_CATEGORIES:
            (self.root / cat).mkdir(parents=True, exist_ok=True)

    def get_category_stats(self) -> Dict[str, int]:
        stats = {}
        for cat in USSR_CATEGORIES:
            d = self.root / cat
            cnt = sum(1 for f in d.iterdir() if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
            stats[cat] = cnt
        return stats

    def get_category_files(self, category: str) -> List[Path]:
        d = self.root / category
        if not d.exists():
            return []
        return sorted([f for f in d.iterdir() if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")])

    def total_photos(self) -> int:
        return sum(self.get_category_stats().values())

    @staticmethod
    def _dhash(img_path: Path) -> str:
        with Image.open(img_path) as im:
            arr = np.asarray(im.convert("L").resize((9, 8), Image.Resampling.LANCZOS))
            return "".join("1" if b else "0" for b in (arr[:, 1:] > arr[:, :-1]).flatten())

    def deduplicate_category(self, category: str) -> int:
        files = self.get_category_files(category)
        seen_md5 = set()
        seen_dh = []
        removed = 0
        for f in files:
            try:
                m = hashlib.md5(f.read_bytes()).hexdigest()
                dh = self._dhash(f)
                if m in seen_md5 or any(sum(a != b for a, b in zip(dh, prev)) <= 4 for prev in seen_dh):
                    f.unlink(missing_ok=True)
                    removed += 1
                else:
                    seen_md5.add(m)
                    seen_dh.append(dh)
            except Exception:
                f.unlink(missing_ok=True)
                removed += 1
        return removed

    def populate_category(self, category: str, target_count: int = 15, progress_cb=None) -> Tuple[int, int]:
        """Скачивает уникальные качественные фото для конкретной тематической папки."""
        from modules.web_image_search import WebImageSearcher

        cat_dir = self.root / category
        cat_dir.mkdir(parents=True, exist_ok=True)
        existing = self.get_category_files(category)

        seen_md5 = set()
        seen_dh = []
        for ef in existing:
            try:
                seen_md5.add(hashlib.md5(ef.read_bytes()).hexdigest())
                seen_dh.append(self._dhash(ef))
            except Exception:
                pass

        if len(existing) >= target_count:
            return 0, len(existing)

        queries = list(USSR_CATEGORIES[category]["queries"])
        searcher = WebImageSearcher()
        seen_urls = set()
        added = 0

        for qi, q in enumerate(queries):
            if len(existing) + added >= target_count:
                break
            if progress_cb:
                progress_cb(f"[{category}] Поиск: {q}")
            hits = searcher.search(q, engine="all", limit=10)
            for hi, h in enumerate(hits):
                if len(existing) + added >= target_count:
                    break
                u = h.get("image_url", "")
                if not u or u in seen_urls:
                    continue
                seen_urls.add(u)
                idx_num = len(existing) + added + 1
                dest = cat_dir / f"{category}_{idx_num:03d}.jpg"
                try:
                    searcher.download_image(u, dest, thumb_url=h.get("thumb_url"))
                    m = hashlib.md5(dest.read_bytes()).hexdigest()
                    if m in seen_md5:
                        dest.unlink(missing_ok=True)
                        continue
                    with Image.open(dest) as im_chk:
                        if im_chk.width < 450 or im_chk.height < 300:
                            dest.unlink(missing_ok=True)
                            continue
                    dh = self._dhash(dest)
                    if any(sum(a != b for a, b in zip(dh, prev)) <= 4 for prev in seen_dh):
                        dest.unlink(missing_ok=True)
                        continue
                    seen_md5.add(m)
                    seen_dh.append(dh)
                    added += 1
                except Exception:
                    dest.unlink(missing_ok=True)

        return added, len(existing) + added

    def _fallback_category_by_keywords(self, text: str) -> str:
        low = text.lower()
        best_cat = "smersh_war"
        best_score = 0
        for cat, info in USSR_CATEGORIES.items():
            score = sum(1 for kw in info["keywords"] if kw in low)
            if score > best_score:
                best_score = score
                best_cat = cat
        return best_cat

    def build_semantic_photo_sequence(
        self,
        chapters_dir: Path,
        audio_chapters_dir: Optional[Path] = None,
        slide_duration_sec: float = 16.0,
        gemini_client=None,
        get_audio_dur_fn=None,
    ) -> List[Path]:
        """
        Разбивает главы на ~16-секундные смысловые блоки, для каждого блока подбирает
        тематическую категорию из библиотеки СССР и возвращает последовательный плейлист фото.
        """
        stats = self.get_category_stats()
        available_cats = [c for c, cnt in stats.items() if cnt > 0]
        if not available_cats:
            raise ValueError("Библиотека фото СССР пуста. Наполните категории во вкладке 2.")

        ch_files = sorted(chapters_dir.glob("chapter_*.txt"))
        if not ch_files:
            raise ValueError("В проекте нет глав (chapters/chapter_*.txt).")

        segments: List[Tuple[str, str]] = []  # (chapter_label, snippet)
        for ch_f in ch_files:
            txt = ch_f.read_text(encoding="utf-8", errors="ignore").strip()
            if not txt:
                continue
            words = txt.split()
            est_sec = len(words) / 2.2  # ~130 wpm спокойного диктора
            if audio_chapters_dir and get_audio_dur_fn:
                mp3_p = audio_chapters_dir / f"{ch_f.stem}.mp3"
                if mp3_p.exists():
                    d = get_audio_dur_fn(mp3_p)
                    if d > 5:
                        est_sec = d
            n_slides = max(1, int(round(est_sec / max(4.0, slide_duration_sec))))
            chunk_w = max(25, len(words) // n_slides)
            for si in range(n_slides):
                part_words = words[si * chunk_w: (si + 1) * chunk_w]
                if not part_words:
                    part_words = words[-chunk_w:]
                segments.append((ch_f.stem, " ".join(part_words[:70])))

        # Классификация сегментов через Gemini батчами по 35 штук
        seg_cats: List[str] = []
        cat_desc = "\n".join(f"- {c}: {USSR_CATEGORIES[c]['title']}" for c in available_cats)
        if gemini_client is not None:
            for b_start in range(0, len(segments), 35):
                batch = segments[b_start: b_start + 35]
                items_txt = "\n".join(f"{i}: {seg[1][:220]}" for i, seg in enumerate(batch))
                prompt = (
                    f"Подбери для каждого фрагмента текста подходящую папку с фото из доступных:\n{cat_desc}\n\n"
                    f"Фрагменты:\n{items_txt}\n\n"
                    f"Верни СТРОГО JSON-массив из {len(batch)} ключей папок (только из списка выше), например [\"smersh_war\", \"stalin\", ...]."
                )
                try:
                    raw = gemini_client.generate(prompt=prompt, temperature=0.2)
                    m_arr = re.search(r"\[.*\]", raw, re.DOTALL)
                    parsed = json.loads(m_arr.group(0) if m_arr else raw)
                    if isinstance(parsed, list) and len(parsed) == len(batch):
                        for item in parsed:
                            c_str = str(item).strip()
                            seg_cats.append(c_str if c_str in available_cats else self._fallback_category_by_keywords(batch[len(seg_cats) - b_start][1]))
                        continue
                except Exception:
                    pass
                for _, snip in batch:
                    fc = self._fallback_category_by_keywords(snip)
                    seg_cats.append(fc if fc in available_cats else available_cats[0])
        else:
            for _, snip in segments:
                fc = self._fallback_category_by_keywords(snip)
                seg_cats.append(fc if fc in available_cats else available_cats[0])

        # Подбираем конкретные фото без повторов подряд
        cat_pools: Dict[str, List[Path]] = {c: self.get_category_files(c) for c in available_cats}
        cat_cursors: Dict[str, int] = {c: 0 for c in available_cats}
        playlist: List[Path] = []
        last_photo: Optional[Path] = None

        for cat in seg_cats:
            pool = cat_pools.get(cat) or cat_pools[available_cats[0]]
            idx = cat_cursors.get(cat, 0) % len(pool)
            chosen = pool[idx]
            if chosen == last_photo and len(pool) > 1:
                idx = (idx + 1) % len(pool)
                chosen = pool[idx]
            cat_cursors[cat] = idx + 1
            playlist.append(chosen)
            last_photo = chosen

        return playlist
