"""
modules/wiki_art_fetcher.py
Бесплатный загрузчик крупных иллюстраций и фэнтези-артов со страниц MediaWiki / Fandom:
- lotr.fandom.com / lotr.fandom.com/ru
- shadowofwar.fandom.com
- harrypotter.fandom.com / harrypotter.fandom.com/ru
- witcher.fandom.com / witcher.fandom.com/ru

Работает через официальный MediaWiki API (api.php) без траты токенов на генерацию картинок.
"""

import os
import re
import json
import socket
import hashlib
import urllib.request
import urllib.parse
from pathlib import Path
from typing import List, Dict, Optional, Tuple
import httpx
from PIL import Image
from io import BytesIO

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

WIKI_APIS = {
    "lotr_ru": "https://lotr.fandom.com/ru/api.php",
    "lotr_en": "https://lotr.fandom.com/api.php",
    "shadowofwar": "https://shadowofwar.fandom.com/api.php",
    "hp_ru": "https://harrypotter.fandom.com/ru/api.php",
    "hp_en": "https://harrypotter.fandom.com/api.php",
}

BAD_FILENAME_PATTERNS = (
    "wiki", "logo", "icon", "flag", "stub", "badge", "arrow", "button",
    "portal", "banner", "symbol", "emblem_tiny", "commons-", "disambig",
    "edit-", "lock-", "star_", "rating", "patreon", "discord", "youtube"
)


class WikiArtFetcher:
    def __init__(self, proxy_url: Optional[str] = None):
        self.proxy_url = (proxy_url or os.environ.get("WIKI_PROXY") or "").strip() or None

    def _resolve_proxy(self) -> Optional[str]:
        if self.proxy_url:
            return self.proxy_url
        try:
            s = socket.socket()
            s.settimeout(0.25)
            ok = (s.connect_ex(("127.0.0.1", 10808)) == 0)
            s.close()
            if ok:
                return "socks5://127.0.0.1:10808"
        except Exception:
            pass
        return None

    def _api_get(self, api_url: str, params: Dict[str, str], timeout: int = 12) -> Dict:
        qs = urllib.parse.urlencode(params)
        proxy = self._resolve_proxy()
        with httpx.Client(proxy=proxy, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(f"{api_url}?{qs}", headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            return resp.json()

    @staticmethod
    def parse_wiki_url(url: str) -> Optional[Tuple[str, str]]:
        """Извлекает (api_url, page_title) из произвольной ссылки на Fandom/MediaWiki."""
        url = url.strip()
        if not url.startswith("http"):
            return None
        parsed = urllib.parse.urlparse(url)
        host = parsed.netloc
        path = parsed.path
        if "/ru/wiki/" in path:
            api_url = f"{parsed.scheme}://{host}/ru/api.php"
            title = urllib.parse.unquote(path.split("/ru/wiki/", 1)[1])
        elif "/wiki/" in path:
            api_url = f"{parsed.scheme}://{host}/api.php"
            title = urllib.parse.unquote(path.split("/wiki/", 1)[1])
        else:
            return None
        title = title.split("#")[0].replace("_", " ").strip()
        return (api_url, title) if title else None

    def search_page_title(self, api_url: str, query: str) -> Optional[str]:
        """Ищет точное название статьи на вики по поисковому запросу."""
        try:
            data = self._api_get(api_url, {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": "3",
                "format": "json",
            })
            hits = data.get("query", {}).get("search", [])
            if hits:
                return hits[0]["title"]
        except Exception:
            pass
        return None

    def get_page_images(
        self,
        api_url: str,
        page_title: str,
        min_width: int = 480,
        min_height: int = 320,
        limit: int = 12,
    ) -> List[Dict[str, str]]:
        """Возвращает список крупных иллюстраций с конкретной статьи Wiki."""
        try:
            data = self._api_get(api_url, {
                "action": "query",
                "titles": page_title,
                "redirects": "1",
                "generator": "images",
                "gimlimit": "50",
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "format": "json",
            })
        except Exception:
            return []

        pages = data.get("query", {}).get("pages", {})
        results: List[Dict[str, str]] = []
        for p in pages.values():
            title_img = str(p.get("title", ""))
            low_name = title_img.lower()
            if any(bad in low_name for bad in BAD_FILENAME_PATTERNS):
                continue

            ii = (p.get("imageinfo") or [{}])[0]
            w = int(ii.get("width") or 0)
            h = int(ii.get("height") or 0)
            mime = str(ii.get("mime") or "")
            img_url = str(ii.get("url") or "")

            if not img_url or not mime.startswith("image/") or "svg" in mime or "gif" in mime:
                continue
            if w < min_width or h < min_height:
                continue

            results.append({
                "title": title_img,
                "page": page_title,
                "width": w,
                "height": h,
                "url": img_url,
                "area": w * h,
            })

        # Сначала самые крупные горизонтальные/широкие арты
        results.sort(key=lambda x: (x["width"] >= x["height"], x["area"]), reverse=True)
        return results[:limit]

    def download_art(self, img_url: str, dest_dir: Path, prefix: str = "art") -> Optional[Path]:
        """Скачивает изображение, проверяет валидность через PIL и сохраняет в JPG."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        sig = hashlib.md5(img_url.encode("utf-8")).hexdigest()[:10]
        safe_prefix = re.sub(r"[^a-zA-Zа-яА-Я0-9]+", "_", prefix).strip("_").lower()[:28] or "art"
        out_path = dest_dir / f"{safe_prefix}_{sig}.jpg"
        if out_path.exists() and out_path.stat().st_size > 15000:
            return out_path

        try:
            proxy = self._resolve_proxy()
            with httpx.Client(
                proxy=proxy,
                timeout=httpx.Timeout(10.0, connect=5.0),
                follow_redirects=True,
            ) as client:
                resp = client.get(img_url, headers={"User-Agent": USER_AGENT})
                resp.raise_for_status()
                raw = resp.content
            im = Image.open(BytesIO(raw)).convert("RGB")
            if im.width < 450 or im.height < 300:
                return None
            im.save(out_path, format="JPEG", quality=93)
            return out_path
        except Exception:
            return None

    def fetch_arts_for_topics(
        self,
        topics_or_urls: List[str],
        dest_dir: Path,
        universe: str = "lotr",
        max_per_topic: int = 3,
        progress_callback=None,
    ) -> List[Path]:
        """
        Принимает список тем (напр. 'Эру Илуватар', 'Melkor') и/или прямых ссылок на статьи Wiki,
        находит крупные арты и сохраняет их в dest_dir.
        """
        apis = (
            [WIKI_APIS["hp_ru"], WIKI_APIS["hp_en"]]
            if universe == "harry_potter"
            else [WIKI_APIS["lotr_ru"], WIKI_APIS["lotr_en"], WIKI_APIS["shadowofwar"]]
        )

        saved_files: List[Path] = []
        seen_urls = set()
        total = max(1, len(topics_or_urls))

        for idx, item in enumerate(topics_or_urls):
            item = item.strip()
            if not item:
                continue
            if progress_callback:
                progress_callback(idx / total, f"Поиск артов в Wiki: {item[:40]}...")

            parsed = self.parse_wiki_url(item)
            candidates: List[Dict[str, str]] = []
            if parsed:
                api_url, title = parsed
                candidates = self.get_page_images(api_url, title, limit=max_per_topic * 2)
            else:
                for api_url in apis:
                    imgs = self.get_page_images(api_url, item, limit=max_per_topic * 2)
                    if not imgs:
                        found_title = self.search_page_title(api_url, item)
                        if found_title:
                            imgs = self.get_page_images(api_url, found_title, limit=max_per_topic * 2)
                    candidates.extend(imgs)
                    if len(candidates) >= max_per_topic:
                        break

            taken = 0
            cdn_blocked = False
            for c in candidates:
                if c["url"] in seen_urls:
                    continue
                seen_urls.add(c["url"])
                saved = self.download_art(c["url"], dest_dir, prefix=item)
                if saved:
                    saved_files.append(saved)
                    taken += 1
                else:
                    cdn_blocked = True
                    if taken == 0 and "wikia.nocookie.net" in c["url"]:
                        break
                if taken >= max_per_topic:
                    break

            # Если CDN Fandom (static.wikia.nocookie.net) недоступен без VPN — подхватываем те же арты через Bing/Yandex
            if taken < max_per_topic and (cdn_blocked or not candidates):
                try:
                    from modules.web_image_search import WebImageSearcher
                    search_topic = parsed[1] if parsed else item
                    suffix = "Harry Potter art" if universe == "harry_potter" else "Tolkien Silmarillion art"
                    hits = WebImageSearcher().search(f"{search_topic} {suffix}", engine="bing", limit=max_per_topic * 3)
                    for h in hits:
                        u = h.get("image_url") or ""
                        if not u or u in seen_urls or "wikia.nocookie.net" in u:
                            continue
                        seen_urls.add(u)
                        saved = self.download_art(u, dest_dir, prefix=search_topic)
                        if saved:
                            saved_files.append(saved)
                            taken += 1
                        if taken >= max_per_topic:
                            break
                except Exception:
                    pass

        if progress_callback:
            progress_callback(1.0, f"Скачано {len(saved_files)} артов в {dest_dir.name}/")
        return saved_files

    def fetch_lore_summary(
        self,
        topics: List[str],
        universe: str = "lotr",
        max_chars_per_topic: int = 1400,
        max_total_chars: int = 5500,
    ) -> str:
        """
        Вытягивает реальные текстовые факты и детали из статей Fandom Wiki (api.php)
        для опоры сценариста — чтобы текст опирался на конкретный лор, а не на общие фразы ИИ.
        """
        apis = (
            [WIKI_APIS["hp_ru"], WIKI_APIS["hp_en"]]
            if universe == "harry_potter"
            else [WIKI_APIS["lotr_ru"], WIKI_APIS["lotr_en"]]
        )
        blocks: List[str] = []
        total_len = 0

        for topic in topics:
            topic = topic.strip()
            if not topic or total_len >= max_total_chars:
                continue
            for api_url in apis:
                try:
                    title = topic
                    data = self._api_get(api_url, {
                        "action": "query",
                        "titles": title,
                        "redirects": "1",
                        "prop": "extracts",
                        "explaintext": "1",
                        "exchars": str(max_chars_per_topic),
                        "format": "json",
                    }, timeout=8)
                    pages = data.get("query", {}).get("pages", {})
                    extract = ""
                    for p in pages.values():
                        if p.get("extract"):
                            extract = str(p["extract"]).strip()
                            title = str(p.get("title", title))
                            break
                    if not extract:
                        found = self.search_page_title(api_url, topic)
                        if found:
                            data2 = self._api_get(api_url, {
                                "action": "query",
                                "titles": found,
                                "redirects": "1",
                                "prop": "extracts",
                                "explaintext": "1",
                                "exchars": str(max_chars_per_topic),
                                "format": "json",
                            }, timeout=8)
                            for p in data2.get("query", {}).get("pages", {}).values():
                                if p.get("extract"):
                                    extract = str(p["extract"]).strip()
                                    title = str(p.get("title", found))
                                    break
                    if extract and len(extract) > 120:
                        snippet = f"[{title}]\n{extract[:max_chars_per_topic]}"
                        blocks.append(snippet)
                        total_len += len(snippet)
                        break
                except Exception:
                    continue

        return "\n\n".join(blocks)
