"""
modules/science_media_library.py
Локальная тематическая библиотека видео (.mp4) и фото (.jpg/.png) для научно-популярных роликов
в стиле «ЭкзоМир» (динозавры, планета Земля, вулканы, астероиды, неандертальцы, океан, ледники).
Позволяет заранее скачать или загрузить файлы на диск, чтобы монтаж шёл мгновенно без ожидания сети.
"""

import hashlib
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set

import config
from modules.pexels_downloader import PexelsDownloader
from modules.pixabay_downloader import PixabayDownloader


SCIENCE_CATEGORIES: Dict[str, Dict[str, object]] = {
    "dinosaurs": {
        "title": "🦖 Динозавры и древние ящеры",
        "keywords": ["dinosaur", "trex", "tyrannosaurus", "triceratops", "sauropod", "pterosaur", "raptor", "динозавр", "ящер", "мезозой", "тираннозавр", "трицератопс"],
        "queries": ["dinosaur", "tyrannosaurus", "triceratops", "pterosaur"],
    },
    "planet_earth": {
        "title": "🌍 Планета Земля, космос, материки",
        "keywords": ["earth", "planet", "space", "globe", "continent", "atmosphere", "cosmos", "земл", "планет", "космос", "материк", "атмосфер"],
        "queries": ["planet earth space", "earth rotation cosmos", "solar system planet"],
    },
    "volcano_catastrophe": {
        "title": "🌋 Вулканы, астероиды, катастрофы",
        "keywords": ["volcano", "lava", "asteroid", "meteor", "explosion", "eruption", "fire", "ash", "вулкан", "лав", "астероид", "метеорит", "взрыв", "катастроф", "пепел"],
        "queries": ["volcano eruption lava", "asteroid meteor space", "wildfire smoke"],
    },
    "prehistoric_nature": {
        "title": "🌿 Древние джунгли, папоротники, леса",
        "keywords": ["jungle", "fern", "forest", "rainforest", "mist", "waterfall", "swamp", "джунгл", "папоротник", "лес", "водопад", "туман", "болот"],
        "queries": ["prehistoric jungle", "tropical rainforest mist", "fern forest waterfall"],
    },
    "ancient_humans": {
        "title": "🪨 Неандертальцы, пещеры, первобытный мир",
        "keywords": ["neanderthal", "cave", "primitive", "stone age", "campfire", "tribe", "human", "неандертал", "пещер", "первобыт", "костер", "племя", "человек"],
        "queries": ["dark cave", "campfire night", "ancient stone ruins"],
    },
    "ice_age_mammals": {
        "title": "❄️ Ледниковый период, ледники, млекопитающие",
        "keywords": ["glacier", "ice", "mammoth", "snow", "arctic", "mammal", "tundra", "ледник", "снег", "мамонт", "млекопитающ", "мороз"],
        "queries": ["glacier ice", "snowy mountains storm", "wild mammal forest"],
    },
    "deep_ocean": {
        "title": "🌊 Древний океан, штормы, подводный мир",
        "keywords": ["ocean", "sea", "underwater", "waves", "storm", "coral", "shark", "океан", "мор", "волн", "шторм", "подводн"],
        "queries": ["ocean waves storm", "deep sea underwater", "underwater coral reef"],
    },
    "fossils_science": {
        "title": "🦴 Окаменелости, скелеты, палеонтология",
        "keywords": ["fossil", "skeleton", "bone", "excavation", "museum", "rock", "strata", "окаменел", "скелет", "кост", "раскопк", "учен", "палеонтол"],
        "queries": ["dinosaur skeleton", "fossil rock", "canyon geological layers"],
    },
}


class ScienceMediaLibrary:
    """Локальная библиотека видео и фото для документалок про Землю, динозавров и эволюцию."""

    VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
    IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

    def __init__(self, root_dir: Optional[Path] = None):
        self.root_dir = root_dir or (config.BASE_DIR / "science_media_library")
        self.root_dir.mkdir(parents=True, exist_ok=True)
        for cat in SCIENCE_CATEGORIES:
            (self.root_dir / cat).mkdir(parents=True, exist_ok=True)

    def get_category_files(self, category: str, include_images: bool = True) -> List[Path]:
        d = self.root_dir / category
        if not d.exists():
            return []
        exts = self.VIDEO_EXTS | (self.IMAGE_EXTS if include_images else set())
        return sorted(f for f in d.iterdir() if f.is_file() and f.suffix.lower() in exts and f.stat().st_size > 10000)

    def get_stats(self) -> Dict[str, Dict[str, int]]:
        stats: Dict[str, Dict[str, int]] = {}
        for cat in SCIENCE_CATEGORIES:
            d = self.root_dir / cat
            v_cnt = 0
            i_cnt = 0
            if d.exists():
                for f in d.iterdir():
                    if not f.is_file() or f.stat().st_size <= 10000:
                        continue
                    ext = f.suffix.lower()
                    if ext in self.VIDEO_EXTS:
                        v_cnt += 1
                    elif ext in self.IMAGE_EXTS:
                        i_cnt += 1
            stats[cat] = {"videos": v_cnt, "images": i_cnt, "total": v_cnt + i_cnt}
        return stats

    def total_files(self) -> int:
        return sum(v["total"] for v in self.get_stats().values())

    def _existing_md5s(self, category_dir: Path) -> Set[str]:
        hashes: Set[str] = set()
        for f in category_dir.iterdir():
            if f.is_file():
                try:
                    hashes.add(hashlib.md5(f.read_bytes()).hexdigest())
                except Exception:
                    pass
        return hashes

    def populate_category(
        self,
        category: str,
        target_videos: int = 6,
        target_images: int = 0,
        progress_cb: Optional[Callable[[str], None]] = None,
    ) -> int:
        """Скачивает уникальные видео (и при желании фото) с Pixabay/Pexels в папку категории."""
        if category not in SCIENCE_CATEGORIES:
            raise ValueError(f"Неизвестная категория: {category}")
        cat_dir = self.root_dir / category
        cat_dir.mkdir(parents=True, exist_ok=True)
        seen_md5 = self._existing_md5s(cat_dir)

        pb = PixabayDownloader()
        px = PexelsDownloader()
        queries = list(SCIENCE_CATEGORIES[category]["queries"])
        added = 0

        cur_videos = len([f for f in self.get_category_files(category, include_images=False)])
        if cur_videos < target_videos:
            for q in queries:
                if cur_videos >= target_videos:
                    break
                if progress_cb:
                    progress_cb(f"[{category}] Поиск видео '{q}'...")
                vids = pb.search_videos(q, limit=6) if pb.is_configured() else []
                if not vids:
                    vids = px.search_videos(q, limit=6)
                for v in vids:
                    if cur_videos >= target_videos:
                        break
                    url = v.get("download_url")
                    if not url:
                        continue
                    vid_id = str(v.get("id") or hashlib.md5(url.encode()).hexdigest()[:10])
                    tmp_p = cat_dir / f"{category}_{vid_id}.mp4"
                    if tmp_p.exists():
                        continue
                    ok = pb.download_file(url, tmp_p) if v.get("source") == "pixabay" else px.download_video_file(url, tmp_p)
                    if ok and tmp_p.exists():
                        h = hashlib.md5(tmp_p.read_bytes()).hexdigest()
                        if h in seen_md5:
                            tmp_p.unlink(missing_ok=True)
                        else:
                            seen_md5.add(h)
                            cur_videos += 1
                            added += 1

        if target_images > 0 and pb.is_configured():
            cur_imgs = len([f for f in cat_dir.iterdir() if f.is_file() and f.suffix.lower() in self.IMAGE_EXTS])
            for q in queries:
                if cur_imgs >= target_images:
                    break
                if progress_cb:
                    progress_cb(f"[{category}] Поиск фото '{q}'...")
                imgs = pb.search_images(q, limit=6)
                for im in imgs:
                    if cur_imgs >= target_images:
                        break
                    url = im.get("download_url")
                    if not url:
                        continue
                    img_id = str(im.get("id") or hashlib.md5(url.encode()).hexdigest()[:10])
                    tmp_p = cat_dir / f"{category}_{img_id}.jpg"
                    if tmp_p.exists():
                        continue
                    if pb.download_file(url, tmp_p) and tmp_p.exists():
                        h = hashlib.md5(tmp_p.read_bytes()).hexdigest()
                        if h in seen_md5:
                            tmp_p.unlink(missing_ok=True)
                        else:
                            seen_md5.add(h)
                            cur_imgs += 1
                            added += 1

        return added

    def match_category(self, query: str, scene_text: str = "") -> str:
        """Подбирает лучшую тематическую папку по ключевым словам запроса и текста сцены."""
        combined = f"{query} {scene_text}".lower()
        best_cat = "planet_earth"
        best_score = 0
        for cat, info in SCIENCE_CATEGORIES.items():
            score = sum(1 for kw in info["keywords"] if kw in combined)
            if score > best_score:
                best_score = score
                best_cat = cat
        return best_cat

    def pick_clip_for_scene(
        self,
        query: str,
        scene_text: str,
        used_paths: Set[str],
        prefer_video: bool = True,
    ) -> Optional[Path]:
        """Возвращает подходящий уникальный локальный файл (MP4 или фото) для сцены."""
        primary_cat = self.match_category(query, scene_text)
        order = [primary_cat] + [c for c in SCIENCE_CATEGORIES if c != primary_cat]
        for cat in order:
            files = self.get_category_files(cat, include_images=True)
            if prefer_video:
                files.sort(key=lambda p: (p.suffix.lower() not in self.VIDEO_EXTS, p.name))
            for f in files:
                if str(f) not in used_paths:
                    used_paths.add(str(f))
                    return f
        # Если все уникальные файлы уже использованы, разрешаем повтор из подходящей категории
        files = self.get_category_files(primary_cat, include_images=True)
        return files[0] if files else None
