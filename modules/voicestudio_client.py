"""
modules/voicestudio_client.py
Клиент для локального нейросетевого синтеза речи через VoiceStudio (http://127.0.0.1:3900)
на базе k2-fsa/OmniVoice (RTX 4060 Ti).

Поддерживает:
1. Автопроверку локального сервера VoiceStudio (:3900) и профилей голосов (/profiles).
2. Прямую генерацию через OpenAI-совместимый REST API (/v1/audio/speech) с высоким качеством (num_step).
3. Разбивку длинных глав Sleep Lore на предложения/абзацы, кэширование фрагментов (resume_cache)
   и бесшовную склейку в MP3/WAV через FFmpeg.
"""

import re
import time
import json
import hashlib
import subprocess
import urllib.request
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable
import imageio_ffmpeg
import config

DEFAULT_VOICESTUDIO_URL = "http://127.0.0.1:3900"


class VoiceStudioClient:
    def __init__(self, base_url: str = DEFAULT_VOICESTUDIO_URL):
        self.base_url = base_url.rstrip("/")

    def is_running(self) -> bool:
        """Проверяет, запущен ли локальный сервер VoiceStudio на порту 3900."""
        try:
            req = urllib.request.Request(
                f"{self.base_url}/.well-known/voicestudio-speech",
                headers={"User-Agent": "VoiceStudioClient"},
            )
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                return resp.status == 200
        except Exception:
            return False

    def list_available_voices(self) -> List[Dict[str, Any]]:
        """Возвращает список голосовых профилей из VoiceStudio (/profiles)."""
        try:
            req = urllib.request.Request(
                f"{self.base_url}/profiles",
                headers={"User-Agent": "VoiceStudioClient"},
            )
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    profiles = data if isinstance(data, list) else data.get("profiles", [])
                    result = []
                    for p in profiles:
                        pid = p.get("id") or p.get("profile_id") or ""
                        name = p.get("name") or pid
                        lang = p.get("language") or ""
                        if pid:
                            result.append({
                                "id": pid,
                                "name": name,
                                "language": lang,
                                "kind": p.get("kind", "clone"),
                                "title": f"{name} ({lang or 'auto'}) [{pid}]",
                            })
                    # Сначала русские и пользовательские (не demo0001)
                    result.sort(key=lambda x: (x["id"] == "demo0001", x["language"] != "ru", x["name"].lower()))
                    return result
        except Exception:
            pass
        return []

    @staticmethod
    def split_text_for_voicestudio(text: str, max_chars: int = 380) -> List[str]:
        """Разбивает текст на фразы по границам предложений без обрыва смысла."""
        paragraphs = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
        chunks: List[str] = []

        for para in paragraphs:
            if len(para) <= max_chars:
                chunks.append(para)
                continue

            sentences = re.split(r"(?<=[.!?…])\s+", para)
            current = ""
            for sent in sentences:
                sent = sent.strip()
                if not sent:
                    continue
                if len(current) + len(sent) + 1 <= max_chars:
                    current = f"{current} {sent}".strip()
                else:
                    if current:
                        chunks.append(current)
                    if len(sent) <= max_chars:
                        current = sent
                    else:
                        # Длинное предложение делим по запятым
                        parts = re.split(r"(?<=[,;:])\s+", sent)
                        sub = ""
                        for part in parts:
                            if len(sub) + len(part) + 1 <= max_chars:
                                sub = f"{sub} {part}".strip()
                            else:
                                if sub:
                                    chunks.append(sub)
                                sub = part
                        current = sub
            if current:
                chunks.append(current)

        return chunks

    def _synthesize_chunk(
        self,
        text: str,
        out_wav: Path,
        voice_id: str,
        language: str = "ru",
        speed: float = 0.96,
        num_step: int = 24,
        model: str = "omnivoice",
        timeout: int = 180,
    ) -> None:
        payload = {
            "model": model,
            "input": text,
            "voice": voice_id,
            "language": language,
            "response_format": "wav",
            "speed": float(speed),
            "num_step": int(num_step),
            "denoise": True,
        }
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        last_err: Optional[Exception] = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(
                    f"{self.base_url}/v1/audio/speech",
                    data=data,
                    headers={"Content-Type": "application/json", "User-Agent": "VoiceStudioClient"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    audio_bytes = resp.read()
                if len(audio_bytes) < 512:
                    raise RuntimeError(f"VoiceStudio вернул слишком короткий аудио-ответ ({len(audio_bytes)} байт).")
                out_wav.write_bytes(audio_bytes)
                return
            except Exception as e:
                last_err = e
                time.sleep(1.5 * (attempt + 1))

        raise RuntimeError(f"Ошибка генерации фрагмента через VoiceStudio: {last_err}")

    def synthesize_to_file(
        self,
        text: str,
        output_path: Path,
        voice_sample_name: Optional[str] = None,
        language: str = "ru",
        speed: float = 0.96,
        num_step: int = 24,
        resume_cache: bool = True,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> Path:
        """
        Озвучивает произвольный по длине текст через локальный VoiceStudio (:3900)
        и сохраняет итоговый файл в MP3 или WAV.
        """
        if not self.is_running():
            raise RuntimeError(
                "Сервер VoiceStudio не запущен (http://127.0.0.1:3900). "
                "Откройте приложение VoiceStudio и повторите попытку."
            )

        from modules.tts_synthesizer import TTSSynthesizer

        clean_text = TTSSynthesizer.clean_voiceover_text(text)
        if not clean_text.strip():
            raise ValueError("Текст для озвучки пуст после очистки разметки.")

        voice_id = voice_sample_name or "narrator_calm_ru"
        chunks = self.split_text_for_voicestudio(clean_text, max_chars=380)
        if not chunks:
            raise ValueError("Не удалось разбить текст на фрагменты для VoiceStudio.")

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        parts_dir = output_path.parent / f"_vs_parts_{output_path.stem}"
        parts_dir.mkdir(parents=True, exist_ok=True)

        wav_files: List[Path] = []
        total = len(chunks)

        for idx, chunk in enumerate(chunks):
            sig = hashlib.md5(f"{voice_id}|{language}|{speed:.2f}|{num_step}|{chunk}".encode("utf-8")).hexdigest()[:12]
            part_wav = parts_dir / f"part_{idx:04d}_{sig}.wav"

            if not (resume_cache and part_wav.exists() and part_wav.stat().st_size > 1000):
                self._synthesize_chunk(
                    text=chunk,
                    out_wav=part_wav,
                    voice_id=voice_id,
                    language=language,
                    speed=speed,
                    num_step=num_step,
                )

            wav_files.append(part_wav)
            if progress_callback:
                progress_callback(idx + 1, total, f"VoiceStudio [{idx + 1}/{total}]: {chunk[:42]}...")

        self._concat_wavs(wav_files, output_path)
        return output_path

    @staticmethod
    def _concat_wavs(wav_files: List[Path], output_path: Path) -> None:
        """Бесшовно склеивает WAV-фрагменты и кодирует в MP3 (или WAV) через FFmpeg."""
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        list_file = output_path.parent / f"_vs_concat_{int(time.time())}.txt"
        try:
            with open(list_file, "w", encoding="utf-8") as lf:
                for wf in wav_files:
                    clean_p = str(wf.resolve()).replace("\\", "/")
                    lf.write(f"file '{clean_p}'\n")

            if output_path.suffix.lower() == ".mp3":
                cmd = [
                    ffmpeg_exe, "-y",
                    "-f", "concat", "-safe", "0", "-i", str(list_file),
                    "-c:a", "libmp3lame", "-b:a", "192k",
                    str(output_path),
                ]
            else:
                cmd = [
                    ffmpeg_exe, "-y",
                    "-f", "concat", "-safe", "0", "-i", str(list_file),
                    "-c:a", "pcm_s16le",
                    str(output_path),
                ]

            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0:
                raise RuntimeError(f"Ошибка склейки FFmpeg: {res.stderr[-500:]}")
        finally:
            if list_file.exists():
                try:
                    list_file.unlink()
                except Exception:
                    pass
