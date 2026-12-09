"""
modules/voxcpm_client.py
Клиент для студийного 48 kHz Storytelling синтеза речи через OpenBMB VoxCPM 2 (RTX 4060 Ti).
Поддерживает:
1. Автозапуск локального микросервера VoxCPM 2 в фоне прямо из веб-интерфейса (без ручных консолей).
2. Чистое клонирование тембра (reference_wav_path) без артефактов обрезки референса и паразитных «С».
3. Управление подачей сказителя (Controllable Storytelling Style Prompt).
4. Кэширование фрагментов на диске (resume_cache) и студийный мастеринг 48 kHz.
"""

import os
import re
import time
import json
import base64
import hashlib
import subprocess
import urllib.request
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable
import config

DEFAULT_VOXCPM_URL = "http://127.0.0.1:8021"
VOICES_DIR = config.BASE_DIR / "assets" / "voices"


class VoxCPMClient:
    STYLE_PRESETS = {
        "bodi_epic": {
            "label": "👑 Bodi — Бархатный баритон (спокойно и потише)",
            "prompt": "A mature male narrator with a deep, velvety baritone voice, rich resonance, and a calm, majestic cadence. The delivery is solemn, slow-paced, and epic, perfectly suited for reading high-fantasy mythologies."
        },
        "sleep_storyteller": {
            "label": "🌙 Древний сказитель у костра (мягкий, глубокий, усыпляющий)",
            "prompt": "calm, deep, warm bedtime storytelling voice, slow unhurried pace, gentle studio narration"
        },
        "documentary_studio": {
            "label": "🎬 Документальный студийный диктор (чистый, уверенный, драматичный)",
            "prompt": "clean studio documentary narrator, deep resonant voice, measured dramatic storytelling"
        },
        "natural_clone": {
            "label": "🎙️ Чистый тембр образца (без дополнительных стилевых инструкций)",
            "prompt": ""
        }
    }

    def __init__(self, base_url: str = DEFAULT_VOXCPM_URL, voices_dir: Optional[Path] = None):
        self.base_url = base_url.rstrip("/")
        self.voices_dir = voices_dir or VOICES_DIR
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        self.venv_python = config.BASE_DIR / ".venv_voxcpm" / "Scripts" / "python.exe"
        self.server_script = config.BASE_DIR / "scripts" / "voxcpm_server.py"

    def is_installed(self) -> bool:
        return self.venv_python.exists() and self.server_script.exists()

    def is_running(self) -> bool:
        try:
            req = urllib.request.Request(f"{self.base_url}/health", headers={"User-Agent": "VoxCPMClient"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return data.get("status") == "ok"
        except Exception:
            pass
        return False

    def get_server_info(self) -> Dict[str, Any]:
        try:
            req = urllib.request.Request(f"{self.base_url}/health", headers={"User-Agent": "VoxCPMClient"})
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                if resp.status == 200:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception:
            pass
        return {"status": "offline"}

    def ensure_server_started(self, wait_seconds: float = 15.0) -> bool:
        """Автоматически запускает фоновый сервер VoxCPM 2, если он еще не запущен."""
        if self.is_running():
            return True
        if not self.is_installed():
            return False

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) if os.name == "nt" else 0
        log_path = config.BASE_DIR / "scratch" / "voxcpm_server.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_f = open(log_path, "a", encoding="utf-8")

        subprocess.Popen(
            [str(self.venv_python), str(self.server_script), "--port", "8021"],
            cwd=str(config.BASE_DIR),
            stdout=log_f,
            stderr=log_f,
            creationflags=creation_flags
        )

        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            if self.is_running():
                return True
            time.sleep(0.5)
        return self.is_running()

    def unload_vram(self) -> None:
        try:
            req = urllib.request.Request(
                f"{self.base_url}/unload",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST"
            )
            urllib.request.urlopen(req, timeout=3)
        except Exception:
            pass

    def list_available_voices(self) -> List[Dict[str, str]]:
        voices = []
        if self.voices_dir.exists():
            for f in sorted(list(self.voices_dir.glob("*.wav")) + list(self.voices_dir.glob("*.mp3"))):
                voices.append({
                    "id": f.name,
                    "title": f.stem.replace("_", " ").title(),
                    "path": str(f.resolve())
                })
        return voices

    def create_voice_by_design(
        self,
        voice_slug: str,
        style_prompt: str,
        sample_text: str = "В начале времён, когда мир ещё не знал ни Солнца, ни Луны, древние леса Средиземья покоились под безмолвным сводом звёзд.",
        speed: float = 0.96,
    ) -> Path:
        """
        Создает новый студийный образец голоса (48 kHz .wav) из текстового описания (Voice Design)
        и сохраняет его в assets/voices/ для стабильного использования на 1-2 часовых историях.
        """
        if not self.ensure_server_started(wait_seconds=18.0):
            raise RuntimeError("Локальный сервер VoxCPM 2 не запущен (порт 8021).")

        clean_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", voice_slug.strip()).strip("_").lower() or "custom_voice"
        out_wav = self.voices_dir / f"{clean_slug}.wav"
        payload = {
            "text": sample_text.strip(),
            "voice": "voice_design_only",
            "style_prompt": style_prompt.strip(),
            "speed": float(speed),
            "cfg_value": 2.2,
            "inference_timesteps": 15,
            "ultimate_clone": False,
        }
        req = urllib.request.Request(
            f"{self.base_url}/synthesize",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "VoxCPMClient"}
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            audio_b64 = res.get("audio_base64", "")
            if not audio_b64:
                raise RuntimeError("Сервер не вернул аудио при генерации голоса.")
            out_wav.write_bytes(base64.b64decode(audio_b64))
        out_wav.with_suffix(".txt").write_text(sample_text.strip(), encoding="utf-8")
        return out_wav

    @staticmethod
    def split_text_for_storytelling(text: str, max_chars: int = 240) -> List[str]:
        """Разбивает текст на плавные законченные предложения для выразительной интонации VoxCPM 2."""
        cleaned = re.sub(r"[\r\n]+", " ", text).strip()
        raw_sentences = re.split(r"(?<=[.!?…;])\s+", cleaned)
        chunks: List[str] = []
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
                if len(s) > max_chars:
                    sub_parts = re.split(r"(?<=[,:\—])\s+", s)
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
        style_prompt: str = "",
        speed: float = 0.95,
        cfg_value: float = 2.1,
        inference_timesteps: int = 12,
        volume_db: float = -4.5,
        resume_cache: bool = True,
        progress_callback: Optional[Callable[[int, int, str], None]] = None
    ) -> Path:
        """
        Синтезирует студийную 48 kHz аудиодорожку через OpenBMB VoxCPM 2.
        При первом вызове сам запускает локальный сервер и скачивает веса модели (один раз).
        """
        from modules.tts_synthesizer import TTSSynthesizer
        from modules.coqui_tts_client import CoquiTTSClient

        output_path.parent.mkdir(parents=True, exist_ok=True)
        clean_narration = TTSSynthesizer.clean_voiceover_text(text)
        chunks = self.split_text_for_storytelling(clean_narration if clean_narration.strip() else text)
        total_chunks = len(chunks)
        if not chunks:
            raise ValueError("Текст для озвучки пуст.")

        if not self.ensure_server_started(wait_seconds=18.0):
            raise RuntimeError(
                "Не удалось запустить локальный сервер VoxCPM 2 (порт 8021). "
                "Проверьте установку в .venv_voxcpm или запустите start_voxcpm.bat."
            )

        voice_id = voice_sample_name or "default"
        if voice_id == "default":
            all_v = self.list_available_voices()
            if all_v:
                voice_id = all_v[0]["id"]

        temp_dir = output_path.parent / f"_voxcpm_parts_{output_path.stem}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        part_files: List[Path] = []

        for idx, chunk in enumerate(chunks):
            sig_src = f"voxcpm2|{voice_id}|{style_prompt}|{speed:.2f}|{cfg_value:.1f}|{inference_timesteps}|{chunk}"
            chunk_sig = hashlib.md5(sig_src.encode("utf-8")).hexdigest()[:12]
            part_file = temp_dir / f"part_{idx:04d}_{chunk_sig}.wav"

            if resume_cache and part_file.exists() and part_file.stat().st_size > 1500:
                if progress_callback:
                    progress_callback(idx + 1, total_chunks, f"VoxCPM2 кэш [{idx+1}/{total_chunks}]: {chunk[:38]}...")
                part_files.append(part_file)
                continue

            if progress_callback:
                note = " (первый запуск загружает модель в GPU...)" if idx == 0 else ""
                progress_callback(idx + 1, total_chunks, f"VoxCPM2 48kHz [{idx+1}/{total_chunks}]{note}: {chunk[:35]}...")

            payload = {
                "text": chunk,
                "voice": voice_id,
                "style_prompt": style_prompt,
                "speed": float(speed),
                "cfg_value": float(cfg_value),
                "inference_timesteps": int(inference_timesteps),
                "ultimate_clone": False,
            }
            data_bytes = json.dumps(payload).encode("utf-8")

            last_err = None
            for _ in range(2):
                try:
                    req = urllib.request.Request(
                        f"{self.base_url}/synthesize",
                        data=data_bytes,
                        headers={"Content-Type": "application/json", "User-Agent": "VoxCPMClient"}
                    )
                    # Таймаут 600с на случай первичной докачки весов openbmb/VoxCPM2 с Hugging Face
                    with urllib.request.urlopen(req, timeout=600) as resp:
                        resp_data = json.loads(resp.read().decode("utf-8"))
                        audio_b64 = resp_data.get("audio_base64", "")
                        if audio_b64:
                            part_file.write_bytes(base64.b64decode(audio_b64))
                            part_files.append(part_file)
                            last_err = None
                            break
                except urllib.error.HTTPError as he:
                    err_body = he.read().decode("utf-8", errors="ignore")
                    last_err = RuntimeError(f"HTTP {he.code}: {err_body}")
                except Exception as e:
                    last_err = e

            if last_err is not None:
                raise RuntimeError(f"Ошибка VoxCPM 2 на фрагменте {idx+1}/{total_chunks} (готовые части сохранены): {last_err}")

        self._concat_48khz_parts(part_files, output_path, volume_db=volume_db)

        if output_path.exists() and output_path.stat().st_size > 1500:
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
            raise RuntimeError("Не удалось собрать итоговый 48 kHz аудиофайл VoxCPM 2.")

        return output_path

    @staticmethod
    def _concat_48khz_parts(parts: List[Path], output_path: Path, volume_db: float = -4.5):
        """Склеивает 48 kHz фрагменты VoxCPM 2 с сохранением студийной чистоты 48000 Hz и мягкой громкостью."""
        if not parts:
            return
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        concat_list = output_path.parent / "concat_voxcpm.txt"
        concat_list.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in parts),
            encoding="utf-8"
        )
        af_chain = (
            "highpass=f=75,"
            "equalizer=f=280:t=q:w=1.2:g=-1.8,"
            "equalizer=f=3000:t=q:w=1.4:g=0.8,"
            "acompressor=threshold=-20dB:ratio=2.0:attack=18:release=180:makeup=1.0,"
            f"volume={volume_db:.1f}dB,"
            "alimiter=limit=0.85:attack=5:release=50"
        )
        cmd = [
            ff, "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(concat_list),
            "-af", af_chain,
            "-ar", "48000",
            "-c:a", "libmp3lame" if output_path.suffix.lower() == ".mp3" else "pcm_s16le",
            "-b:a", "256k",
            str(output_path)
        ]
        subprocess.run(cmd, capture_output=True, errors="ignore")
        concat_list.unlink(missing_ok=True)
