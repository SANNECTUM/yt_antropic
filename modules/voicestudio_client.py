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

_ACCENTIZER = None
_FANTASY_STRESS_OVERRIDES = {
    "Илуватар": "Илу\u0301ватар",
    "Илуватара": "Илу\u0301ватара",
    "Илуватару": "Илу\u0301ватару",
    "Саурон": "Сауро\u0301н",
    "Саурона": "Сауро\u0301на",
    "Саурону": "Сауро\u0301ну",
    "Сауроном": "Сауро\u0301ном",
    "Мелькор": "Мелько\u0301р",
    "Мелькора": "Мелько\u0301ра",
    "Мелькору": "Мелько\u0301ру",
    "Моргот": "Мо\u0301ргот",
    "Моргота": "Мо\u0301ргота",
    "Валинор": "Валино\u0301р",
    "Валинора": "Валино\u0301ра",
    "Валиноре": "Валино\u0301ре",
    "Сильмариллион": "Сильмариллио\u0301н",
    "Сильмариллы": "Сильмари\u0301ллы",
    "Сильмарилл": "Сильмари\u0301лл",
    "Нуменор": "Нумено\u0301р",
    "Нуменора": "Нумено\u0301ра",
    "Нуменоре": "Нумено\u0301ре",
    "Элронд": "Э\u0301лронд",
    "Элронда": "Э\u0301лронда",
    "Гэндальф": "Ге\u0301ндальф",
    "Гэндальфа": "Ге\u0301ндальфа",
    "Гэндальфу": "Ге\u0301ндальфу",
    "Гендальф": "Ге\u0301ндальф",
    "Гендальфа": "Ге\u0301ндальфа",
    "Гендальфу": "Ге\u0301ндальфу",
    "Саруман": "Сарума\u0301н",
    "Сарумана": "Сарума\u0301на",
    "Галадриэль": "Галадриэ\u0301ль",
    "Арагорн": "Араго\u0301рн",
    "Арагорна": "Араго\u0301рна",
    "Ривенделл": "Ри\u0301венделл",
    "Ривенделле": "Ри\u0301венделле",
    "Лотлориэн": "Лотлориэ\u0301н",
    "Гондор": "Го\u0301ндор",
    "Гондора": "Го\u0301ндора",
    "Гондоре": "Го\u0301ндоре",
    "Мордор": "Мо\u0301рдор",
    "Мордора": "Мо\u0301рдора",
    "Назгул": "Назгу\u0301л",
    "Назгулы": "Назгу\u0301лы",
    "Назгулов": "Назгу\u0301лов",
    "Хогвартс": "Хо\u0301гвартс",
    "Хогвартса": "Хо\u0301гвартса",
    "Хогвартсе": "Хо\u0301гвартсе",
    "Дамблдор": "Да\u0301мблдор",
    "Дамблдора": "Да\u0301мблдора",
    "Волан-де-Морт": "Волан-де-Мо\u0301рт",
    "Волан-де-Морта": "Волан-де-Мо\u0301рта",
    "Слизерин": "Сли\u0301зерин",
    "Слизерина": "Сли\u0301зерина",
    "Гриффиндор": "Гриффиндо\u0301р",
    "Гриффиндора": "Гриффиндо\u0301ра",
    "Пуффендуй": "Пуффенду\u0301й",
    "Когтевран": "Когтевра\u0301н",
    "Азкабан": "Азкаба\u0301н",
    "Азкабане": "Азкаба\u0301не",
    "Гринготтс": "Гри\u0301нготтс",
    "Хогсмид": "Хо\u0301гсмид",
    "Олливандер": "Оллива\u0301ндер",
}


def _get_accentizer():
    global _ACCENTIZER
    if _ACCENTIZER is None:
        from ruaccent import RUAccent
        acc = RUAccent()
        acc.load(omograph_model_size="turbo3.1", use_dictionary=True, tiny_mode=False)
        _ACCENTIZER = acc
    return _ACCENTIZER


def apply_russian_stresses(text: str) -> str:
    """
    Точечно расставляет русские ударения для имён Толкина и Гарри Поттера
    в формате Unicode combining acute (\u0301).
    Массовый RUAccent по всем словам отключён, так как избыточные \u0301
    ломают субсловную токенизацию OmniVoice на окончаниях (напр. 'камней' -> 'камной').
    """
    if not text or not text.strip():
        return text
    stressed = text
    for word, stressed_word in _FANTASY_STRESS_OVERRIDES.items():
        pat = re.compile(r"(?<!\w)" + re.escape(word) + r"(?!\w)", re.IGNORECASE)
        stressed = pat.sub(lambda m: stressed_word if m.group(0)[0].isupper() else stressed_word.lower(), stressed)
    return stressed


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
    def split_text_for_voicestudio(text: str, max_chars: int = 850) -> List[str]:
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
        num_step: int = 16,
        denoise: bool = False,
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
            "denoise": bool(denoise),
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
        num_step: int = 16,
        denoise: bool = False,
        resume_cache: bool = True,
        auto_stress: bool = True,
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
        chunks = self.split_text_for_voicestudio(clean_text, max_chars=550)
        if not chunks:
            raise ValueError("Не удалось разбить текст на фрагменты для VoiceStudio.")

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        parts_dir = output_path.parent / f"_vs_parts_{output_path.stem}"
        parts_dir.mkdir(parents=True, exist_ok=True)

        wav_files: List[Path] = []
        total = len(chunks)

        for idx, chunk in enumerate(chunks):
            chunk_to_speak = apply_russian_stresses(chunk) if (auto_stress and language == "ru") else chunk
            sig = hashlib.md5(f"{voice_id}|{language}|{speed:.2f}|{num_step}|{denoise}|{auto_stress}|{chunk_to_speak}".encode("utf-8")).hexdigest()[:12]
            part_wav = parts_dir / f"part_{idx:04d}_{sig}.wav"

            if not (resume_cache and part_wav.exists() and part_wav.stat().st_size > 1000):
                self._synthesize_chunk(
                    text=chunk_to_speak,
                    out_wav=part_wav,
                    voice_id=voice_id,
                    language=language,
                    speed=speed,
                    num_step=num_step,
                    denoise=denoise,
                )

            wav_files.append(part_wav)
            if progress_callback:
                progress_callback(idx + 1, total, f"VoiceStudio [{idx + 1}/{total}]: {chunk[:42]}...")

        self._concat_wavs(wav_files, output_path)
        return output_path

    @staticmethod
    def _concat_wavs(wav_files: List[Path], output_path: Path, pause_sec: float = 0.35) -> None:
        """Плавно склеивает WAV-фрагменты (микро-fade по краям + пауза между блоками) и кодирует в MP3/WAV."""
        import array
        import wave

        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        combined_wav = output_path.parent / f"_vs_combined_{int(time.time())}.wav"
        try:
            params = None
            merged = array.array("h")
            for idx, wf in enumerate(wav_files):
                with wave.open(str(wf), "rb") as w:
                    cur_params = (w.getnchannels(), w.getsampwidth(), w.getframerate())
                    if params is None:
                        params = cur_params
                    elif cur_params != params:
                        raise ValueError("Incompatible WAV parameters")
                    samples = array.array("h")
                    samples.frombytes(w.readframes(w.getnframes()))

                nchannels, _, sr = params
                n_frames = len(samples) // nchannels
                if n_frames > 0:
                    fade_in_frames = min(n_frames // 4, int(sr * 0.015))
                    fade_out_ms = 0.060 if idx == len(wav_files) - 1 else 0.025
                    fade_out_frames = min(n_frames // 4, int(sr * fade_out_ms))
                    for f in range(fade_in_frames):
                        gain = f / fade_in_frames
                        for ch in range(nchannels):
                            pos = f * nchannels + ch
                            samples[pos] = int(samples[pos] * gain)
                    for f in range(fade_out_frames):
                        gain = (fade_out_frames - f) / fade_out_frames
                        for ch in range(nchannels):
                            pos = (n_frames - fade_out_frames + f) * nchannels + ch
                            samples[pos] = int(samples[pos] * gain)
                    merged.extend(samples)

                import random as _rnd
                rng_p = _rnd.Random(idx * 7919 + n_frames)
                silence_sec = rng_p.uniform(0.24, 0.56) if idx < len(wav_files) - 1 else 0.45
                silence_len = int(sr * silence_sec) * nchannels
                if silence_len > 0:
                    # Мягкий естественный студийный room-tone вместо мёртвого цифрового нуля [0]
                    room_floor = array.array("h", (rng_p.randint(-3, 3) for _ in range(silence_len)))
                    merged.extend(room_floor)

            if params is None:
                raise RuntimeError("Нет аудиофрагментов для склейки.")

            with wave.open(str(combined_wav), "wb") as out_w:
                out_w.setnchannels(params[0])
                out_w.setsampwidth(params[1])
                out_w.setframerate(params[2])
                out_w.writeframes(merged.tobytes())

            if output_path.suffix.lower() == ".mp3":
                cmd = [
                    ffmpeg_exe, "-y",
                    "-i", str(combined_wav),
                    "-af", "highpass=f=65,equalizer=f=175:t=q:w=1.2:g=1.4,lowpass=f=14800",
                    "-c:a", "libmp3lame", "-b:a", "192k",
                    str(output_path),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0:
                    raise RuntimeError(f"Ошибка кодирования MP3 в FFmpeg: {res.stderr[-500:]}")
            else:
                import shutil
                shutil.move(str(combined_wav), str(output_path))
        finally:
            if combined_wav.exists():
                try:
                    combined_wav.unlink()
                except Exception:
                    pass
