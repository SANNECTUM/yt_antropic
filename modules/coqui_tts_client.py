"""
modules/coqui_tts_client.py
Клиент для локального нейросетевого синтеза речи через Coqui XTTS-v2 на RTX 4060 Ti.
Поддерживает:
1. Автодетект локального сервера XTTS (http://127.0.0.1:8020/health).
2. Клонирование голоса по 6-10 секундному аудиосэмплу (Voice Cloning).
3. Пакетную разбивку длинных сценариев на смысловые фразы с объединением в единый MP3/WAV.
4. Прямой fallback на библиотеку TTS в Python, если сервер не запущен.
"""

import os
import re
import json
import base64
import urllib.request
import urllib.error
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable

DEFAULT_XTTS_URL = "http://127.0.0.1:8020"
VOICES_DIR = Path("assets/voices")


class CoquiTTSClient:
    def __init__(self, base_url: str = DEFAULT_XTTS_URL, voices_dir: Optional[Path] = None):
        self.base_url = base_url.rstrip("/")
        self.voices_dir = voices_dir or VOICES_DIR
        self.voices_dir.mkdir(parents=True, exist_ok=True)

    def is_running(self) -> bool:
        """Проверяет, запущен ли локальный сервер Coqui XTTS на порту 8020 и готова ли модель."""
        try:
            req = urllib.request.Request(f"{self.base_url}/health", headers={"User-Agent": "CoquiClient"})
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return data.get("status") == "ok" and data.get("ready", True)
        except Exception:
            pass
        return False

    def get_server_info(self) -> Dict[str, Any]:
        """Возвращает информацию о видеокарте и модели с локального сервера."""
        try:
            req = urllib.request.Request(f"{self.base_url}/health", headers={"User-Agent": "CoquiClient"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception:
            pass
        return {"status": "offline", "device": "unknown"}

    def list_available_voices(self) -> List[Dict[str, str]]:
        """Возвращает список образцов голосов для клонирования из assets/voices."""
        voices = []
        if self.voices_dir.exists():
            for f in sorted(list(self.voices_dir.glob("*.wav")) + list(self.voices_dir.glob("*.mp3"))):
                name = f.stem.replace("_", " ").title()
                voices.append({
                    "id": f.name,
                    "title": name,
                    "path": str(f.resolve())
                })
        return voices

    def save_voice_sample(self, file_name: str, file_bytes: bytes) -> Path:
        """Сохраняет загруженный пользователем аудиосэмпл для клонирования."""
        clean_name = re.sub(r'[^\w\-_.]', '_', file_name)
        dest = self.voices_dir / clean_name
        dest.write_bytes(file_bytes)
        return dest

    def split_text_for_xtts(self, text: str, max_chars: int = 220) -> List[str]:
        """
        Разбивает длинный сценарий на предложения с пунктуацией.
        XTTS-v2 выдает максимальное кинематографичное качество на фразах до 200-250 символов.
        """
        cleaned = re.sub(r'[\r\n]+', ' ', text).strip()
        # Разбиваем по знакам препинания (. ! ? ... ;)
        raw_sentences = re.split(r'(?<=[.!?…;])\s+', cleaned)
        chunks = []
        current = ""

        for s in raw_sentences:
            s = s.strip()
            if not s:
                continue
            if len(current) + len(s) + 1 <= max_chars:
                current = (current + " " + s).strip()
            else:
                if current:
                    chunks.append(current)
                # Если отдельное предложение длиннее max_chars, делим по запятым
                if len(s) > max_chars:
                    sub_parts = re.split(r'(?<=[,:\—])\s+', s)
                    sub_curr = ""
                    for sp in sub_parts:
                        if len(sub_curr) + len(sp) + 1 <= max_chars:
                            sub_curr = (sub_curr + " " + sp).strip()
                        else:
                            if sub_curr:
                                chunks.append(sub_curr)
                            sub_curr = sp
                    if sub_curr:
                        chunks.append(sub_curr)
                    current = ""
                else:
                    current = s

        if current:
            chunks.append(current)

        return chunks or [cleaned]

    def synthesize_to_file(
        self,
        text: str,
        output_path: Path,
        voice_sample_name: Optional[str] = None,
        language: str = "ru",
        speed: float = 1.0,
        resume_cache: bool = True,
        progress_callback: Optional[Callable[[int, int, str], None]] = None
    ) -> Path:
        """
        Синтезирует речь через локальный сервер XTTS / F5-TTS на RTX 4060 Ti.
        Поддерживает регулировку темпа (speed) и докачку с последнего готового фрагмента
        (resume_cache=True), чтобы на длинных 1-2 часовых историях прогресс никогда не терялся.
        """
        import hashlib
        from modules.tts_synthesizer import TTSSynthesizer

        output_path.parent.mkdir(parents=True, exist_ok=True)
        clean_narration = TTSSynthesizer.clean_voiceover_text(text)
        chunks = self.split_text_for_xtts(clean_narration if clean_narration.strip() else text)
        total_chunks = len(chunks)

        if not chunks:
            raise ValueError("Текст для озвучки пуст.")

        # Определяем путь к сэмплу голоса
        voice_file = None
        if voice_sample_name:
            cand = self.voices_dir / voice_sample_name
            if cand.exists():
                voice_file = cand
        if not voice_file:
            all_v = self.list_available_voices()
            if all_v:
                voice_file = Path(all_v[0]["path"])

        if not self.is_running():
            # Попытка прямого вызова если библиотека TTS доступна локально
            try:
                from TTS.api import TTS
                return self._synthesize_direct_tts(chunks, voice_file, output_path, language, progress_callback)
            except ImportError:
                raise RuntimeError(
                    "Локальный сервер Coqui XTTS не запущен (http://127.0.0.1:8020).\n"
                    "Для запуска на видеокарте RTX 4060 Ti выполните: start_xtts.bat"
                )

        temp_dir = output_path.parent / f"_xtts_parts_{output_path.stem}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        part_files: List[Path] = []
        voice_id = voice_file.name if voice_file else "default"

        # Освобождаем VRAM у соседнего VoxCPM 2 (если он был активен на 8 GB GPU)
        try:
            from modules.voxcpm_client import VoxCPMClient
            VoxCPMClient().unload_vram()
        except Exception:
            pass

        for idx, chunk in enumerate(chunks):
            chunk_sig = hashlib.md5(f"{voice_id}|{language}|{speed:.2f}|{chunk}".encode("utf-8")).hexdigest()[:12]
            part_file = temp_dir / f"part_{idx:04d}_{chunk_sig}.wav"

            if resume_cache and part_file.exists() and part_file.stat().st_size > 1000:
                if progress_callback:
                    progress_callback(idx + 1, total_chunks, f"Кэш GPU [{idx+1}/{total_chunks}]: {chunk[:38]}...")
                part_files.append(part_file)
                continue

            if progress_callback:
                progress_callback(idx + 1, total_chunks, f"XTTS GPU [{idx+1}/{total_chunks}]: {chunk[:38]}...")

            payload = {
                "text": chunk,
                "language": language,
                "voice": voice_id,
                "speed": float(speed),
            }
            data_bytes = json.dumps(payload).encode("utf-8")

            last_err = None
            for attempt in range(2):
                try:
                    req = urllib.request.Request(
                        f"{self.base_url}/synthesize",
                        data=data_bytes,
                        headers={"Content-Type": "application/json", "User-Agent": "CoquiClient"}
                    )
                    with urllib.request.urlopen(req, timeout=180) as resp:
                        resp_data = json.loads(resp.read().decode("utf-8"))
                        audio_b64 = resp_data.get("audio_base64", "")
                        if audio_b64:
                            part_file.write_bytes(base64.b64decode(audio_b64))
                            part_files.append(part_file)
                            last_err = None
                            break
                except Exception as e:
                    last_err = e

            if last_err is not None:
                raise RuntimeError(f"Ошибка синтеза на фрагменте {idx+1}/{total_chunks} (прогресс сохранен, можно продолжить): {last_err}")

        # Склейка через FFmpeg со студийным мастерингом
        self._concat_audio_parts(part_files, output_path)

        # Очищаем временный кэш только после успешной сборки итогового файла
        if output_path.exists() and output_path.stat().st_size > 1000:
            for pf in temp_dir.glob("*.wav"):
                try:
                    pf.unlink(missing_ok=True)
                except Exception:
                    pass
            try:
                temp_dir.rmdir()
            except Exception:
                pass
        else:
            raise RuntimeError("Не удалось собрать итоговый аудиофайл озвучки.")

        return output_path

    def _synthesize_direct_tts(
        self,
        chunks: List[str],
        voice_file: Optional[Path],
        output_path: Path,
        language: str,
        progress_callback: Optional[Callable[[int, int, str], None]] = None
    ) -> Path:
        """Прямой локальный рендер через библиотеку TTS (если установлена)."""
        import torch
        from TTS.api import TTS

        device = "cuda" if torch.cuda.is_available() else "cpu"
        tts = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to(device)

        temp_dir = output_path.parent / "_temp_xtts_direct"
        temp_dir.mkdir(parents=True, exist_ok=True)
        part_files = []

        try:
            for idx, chunk in enumerate(chunks):
                if progress_callback:
                    progress_callback(idx + 1, len(chunks), f"XTTS GPU: фрагмент {idx+1}/{len(chunks)}...")
                part_p = temp_dir / f"chunk_{idx:04d}.wav"
                tts.tts_to_file(
                    text=chunk,
                    speaker_wav=str(voice_file) if voice_file else None,
                    language=language,
                    file_path=str(part_p)
                )
                if part_p.exists():
                    part_files.append(part_p)

            self._concat_audio_parts(part_files, output_path)
        finally:
            for pf in part_files:
                try:
                    pf.unlink(missing_ok=True)
                except Exception:
                    pass
            try:
                temp_dir.rmdir()
            except Exception:
                pass

        return output_path

    @staticmethod
    def _concat_audio_parts(parts: List[Path], output_path: Path, studio_mastering: bool = True):
        """Склеивает аудиочасти через FFmpeg и применяет студийный мастеринг дикторского голоса."""
        if not parts:
            return

        import shutil
        import subprocess

        ff = shutil.which("ffmpeg")
        if not ff:
            try:
                import imageio_ffmpeg
                ff = imageio_ffmpeg.get_ffmpeg_exe()
            except Exception:
                ff = "ffmpeg"

        concat_list = output_path.parent / "concat_audio.txt"
        with open(concat_list, "w", encoding="utf-8") as f:
            for p in parts:
                f.write(f"file '{p.resolve().as_posix()}'\n")

        cmd = [
            ff, "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
        ]
        if studio_mastering:
            # Мягкий бархатный мастеринг для «Историй на ночь» (Sleep Lore):
            # 1) лёгкий шумодав nr=6 + тёплый срез низа (70 Гц) и мягкий верх (9 кГц — убирает резкость, не даёт проснуться)
            # 2) +2.0 dB @ 160Hz (мягкая грудная теплота), -2.0 dB @ 320Hz (без бубнежа), -1.5 dB @ 3kHz (убирает резкость), -3.5 dB @ 6.5kHz (шёлковые с/ш)
            # 3) плавный мягкий компрессор (attack=25ms, release=250ms) + деликатный лимитер — ровный убаюкивающий звук без скачков громкости
            af_chain = (
                "afftdn=nf=-38:nr=6:nt=w,"
                "highpass=f=70,"
                "lowpass=f=9000,"
                "equalizer=f=160:t=q:w=1.2:g=2.0,"
                "equalizer=f=320:t=q:w=1.2:g=-2.0,"
                "equalizer=f=3000:t=q:w=1.4:g=-1.5,"
                "equalizer=f=6500:t=q:w=1.8:g=-3.5,"
                "agate=threshold=0.008:ratio=2.0:attack=15:release=180,"
                "acompressor=threshold=-20dB:ratio=1.8:attack=25:release=250:makeup=1.5,"
                "alimiter=limit=0.92:attack=8:release=80"
            )
            cmd.extend(["-af", af_chain])

        cmd.extend([
            "-ar", "44100",
            "-c:a", "libmp3lame" if output_path.suffix.lower() == ".mp3" else "pcm_s16le",
            "-b:a", "256k",
            str(output_path)
        ])
        subprocess.run(cmd, capture_output=True, errors="ignore")
        try:
            concat_list.unlink(missing_ok=True)
        except Exception:
            pass
