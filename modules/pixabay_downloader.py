"""
modules/pixabay_downloader.py
Парсер и загрузчик стоковых HD/4K видео и изображений с Pixabay (https://pixabay.com/api/docs/).
Идеально подходит для научно-популярных документалок про динозавров, планету Земля, космос и древних людей.
Поддерживает прокси (SOCKS5/HTTP) через detect_local_proxy().
"""

import os
from pathlib import Path
from typing import Any, Dict, List, Optional
from curl_cffi import requests

import config
from modules.pexels_downloader import detect_local_proxy, logger


PIXABAY_VIDEO_API = "https://pixabay.com/api/videos/"
PIXABAY_IMAGE_API = "https://pixabay.com/api/"


class PixabayDownloader:
    """Клиент официального Pixabay API (видео + фото/иллюстрации) с поддержкой прокси."""

    def __init__(self, api_key: Optional[str] = None, proxy: Optional[str] = None):
        self.api_key = (api_key or config.PIXABAY_API_KEY or os.getenv("PIXABAY_API_KEY", "")).strip()
        raw_proxy = proxy if proxy is not None else (os.getenv("PIXABAY_PROXY") or os.getenv("PEXELS_PROXY") or detect_local_proxy())
        if raw_proxy and raw_proxy.startswith("socks5://"):
            raw_proxy = "socks5h://" + raw_proxy[len("socks5://"):]
        self.proxy = raw_proxy

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _get_session(self) -> requests.Session:
        sess = requests.Session(impersonate="chrome120")
        if self.proxy:
            sess.proxies = {"http": self.proxy, "https": self.proxy}
        sess.headers.update({
            "accept": "application/json",
            "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        })
        return sess

    def search_videos(
        self,
        query: str,
        limit: int = 10,
        video_type: str = "all",
        min_width: int = 1280,
    ) -> List[Dict[str, Any]]:
        """
        Ищет стоковые и CGI/анимационные видео на Pixabay.
        Возвращает список словарей в формате, совместимом с PexelsDownloader.
        """
        clean_q = (query or "").strip()
        if not clean_q or not self.api_key:
            return []

        per_page = max(3, min(50, int(limit)))
        params = {
            "key": self.api_key,
            "q": clean_q,
            "video_type": video_type,
            "min_width": min_width,
            "per_page": per_page,
            "safesearch": "true",
            "lang": "en",
        }
        try:
            sess = self._get_session()
            resp = sess.get(PIXABAY_VIDEO_API, params=params, timeout=12)
            if resp.status_code != 200:
                logger.warning(f"Pixabay video API HTTP {resp.status_code}: {resp.text[:160]}")
                return []
            data = resp.json()
            hits = data.get("hits") or []
            results: List[Dict[str, Any]] = []
            for item in hits:
                videos = item.get("videos") or {}
                # Предпочитаем large (Full HD/4K) -> medium (HD) -> small
                chosen = None
                for tier in ("large", "medium", "small", "tiny"):
                    cand = videos.get(tier)
                    if cand and cand.get("url"):
                        chosen = cand
                        break
                if not chosen:
                    continue
                results.append({
                    "id": f"pixabay_v_{item.get('id')}",
                    "source": "pixabay",
                    "title": item.get("tags") or clean_q,
                    "duration": float(item.get("duration") or 10),
                    "width": int(chosen.get("width") or 1280),
                    "height": int(chosen.get("height") or 720),
                    "download_url": chosen["url"],
                    "thumbnail": chosen.get("thumbnail") or "",
                    "page_url": item.get("pageURL") or "",
                })
            return results[:limit]
        except Exception as e:
            logger.warning(f"Ошибка поиска видео Pixabay ({clean_q}): {e}")
            return []

    def search_images(
        self,
        query: str,
        limit: int = 10,
        image_type: str = "all",
        min_width: int = 1280,
    ) -> List[Dict[str, Any]]:
        """Ищет HD-фотографии и иллюстрации на Pixabay (фото, 3D-рендеры, CGI-арты)."""
        clean_q = (query or "").strip()
        if not clean_q or not self.api_key:
            return []

        per_page = max(3, min(50, int(limit)))
        params = {
            "key": self.api_key,
            "q": clean_q,
            "image_type": image_type,
            "orientation": "horizontal",
            "min_width": min_width,
            "per_page": per_page,
            "safesearch": "true",
            "lang": "en",
        }
        try:
            sess = self._get_session()
            resp = sess.get(PIXABAY_IMAGE_API, params=params, timeout=12)
            if resp.status_code != 200:
                logger.warning(f"Pixabay image API HTTP {resp.status_code}: {resp.text[:160]}")
                return []
            data = resp.json()
            hits = data.get("hits") or []
            results: List[Dict[str, Any]] = []
            for item in hits:
                url = item.get("fullHDURL") or item.get("largeImageURL") or item.get("webformatURL")
                if not url:
                    continue
                results.append({
                    "id": f"pixabay_i_{item.get('id')}",
                    "source": "pixabay_image",
                    "title": item.get("tags") or clean_q,
                    "width": int(item.get("imageWidth") or 1280),
                    "height": int(item.get("imageHeight") or 720),
                    "download_url": url,
                    "thumbnail": item.get("previewURL") or "",
                    "page_url": item.get("pageURL") or "",
                })
            return results[:limit]
        except Exception as e:
            logger.warning(f"Ошибка поиска фото Pixabay ({clean_q}): {e}")
            return []

    def download_file(self, url: str, dest_path: Path) -> bool:
        """Скачивает MP4 или изображение с Pixabay на диск."""
        if not url:
            return False
        try:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            sess = self._get_session()
            resp = sess.get(url, timeout=120)
            if resp.status_code == 200 and len(resp.content) > 10000:
                dest_path.write_bytes(resp.content)
                return True
            logger.warning(f"Pixabay download failed ({resp.status_code}, {len(resp.content)} bytes): {url}")
            return False
        except Exception as e:
            logger.warning(f"Ошибка скачивания файла Pixabay: {e}")
            return False
