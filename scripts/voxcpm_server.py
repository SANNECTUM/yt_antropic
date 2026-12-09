"""
scripts/voxcpm_server.py
Локальный студийный микросервер нейроозвучки нового поколения:
OpenBMB VoxCPM 2 (openbmb/VoxCPM2) — 48 kHz AudioVAE V2, 30 языков (включая русский),
выразительный Storytelling и чистое клонирование тембра без склеек референса.

Адаптировано под NVIDIA RTX 4060 Ti (8 GB VRAM):
- Автоматически выгружает F5-TTS (порт 8020) из VRAM перед загрузкой VoxCPM 2.
- Отключает проблемный на Windows Triton (optimize=False) и тяжелый внешний денойзер (load_denoiser=False).
- Поддерживает POST /unload для освобождения VRAM обратно при необходимости.

Запуск:
    .venv_voxcpm\Scripts\python.exe scripts/voxcpm_server.py --port 8021
"""

import os
import sys
import gc
import inspect
import json
import base64
import argparse
import tempfile
import subprocess
import urllib.request
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

_scripts_dir = str(os.path.dirname(sys.executable))
if _scripts_dir not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _scripts_dir + os.pathsep + os.environ.get("PATH", "")

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

VOICES_DIR = ROOT_DIR / "assets" / "voices"
VOICES_DIR.mkdir(parents=True, exist_ok=True)

_VOX_MODEL = None
_SAMPLE_RATE = 48000
_DEVICE = "cuda"
_LOAD_ERROR = None


def free_peer_vram(peer_port: int = 8020):
    """Просит соседний TTS-сервер (например, F5-TTS на порту 8020) освободить видеопамять 8 GB GPU."""
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{peer_port}/unload",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=3):
            print(f"[*] Соседний сервер :{peer_port} выгрузил модель из VRAM.")
    except Exception:
        pass


def unload_vox_model():
    """Освобождает VRAM от VoxCPM 2 по запросу /unload."""
    global _VOX_MODEL
    _VOX_MODEL = None
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass
    print("[*] VoxCPM 2 выгружена из VRAM по запросу /unload.")


def get_vox_model():
    """Ленивая загрузка OpenBMB VoxCPM 2 в память RTX 4060 Ti (8 GB)."""
    global _VOX_MODEL, _SAMPLE_RATE, _DEVICE, _LOAD_ERROR
    if _VOX_MODEL is not None:
        return _VOX_MODEL

    free_peer_vram(8020)

    try:
        import torch
        from voxcpm import VoxCPM

        _DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"[*] Загрузка OpenBMB/VoxCPM2 на устройстве {_DEVICE.upper()}...")
        if _DEVICE == "cuda":
            torch.cuda.empty_cache()
            gpu_name = torch.cuda.get_device_name(0)
            vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
            print(f"[*] Видеокарта: {gpu_name} ({vram_gb:.1f} GB VRAM)")

        sig = inspect.signature(VoxCPM.from_pretrained)
        load_kwargs = {"load_denoiser": False}
        if "optimize" in sig.parameters:
            load_kwargs["optimize"] = False

        _VOX_MODEL = VoxCPM.from_pretrained("openbmb/VoxCPM2", **load_kwargs)
        _SAMPLE_RATE = int(getattr(getattr(_VOX_MODEL, "tts_model", None), "sample_rate", 48000) or 48000)
        _LOAD_ERROR = None
        print(f"[+] VoxCPM 2 успешно загружена в VRAM! Частота дискретизации: {_SAMPLE_RATE} Hz")
        return _VOX_MODEL
    except Exception as e:
        _LOAD_ERROR = str(e)
        print(f"[-] Ошибка загрузки VoxCPM 2: {e}")
        raise


def get_ref_text(speaker_wav: str) -> str:
    if not speaker_wav:
        return ""
    txt_path = Path(speaker_wav).with_suffix(".txt")
    if txt_path.exists():
        return txt_path.read_text(encoding="utf-8").strip()
    return ""


def polish_and_speed_wav(wav_path: str, speed: float = 1.0, fade_in_ms: int = 18, fade_out_ms: int = 28, pad_ms: int = 140):
    """Плавные микро-фейды краев (0 щелчков и паразитных хвостов) + точная подстройка темпа речи."""
    import numpy as np
    import soundfile as sf

    if abs(speed - 1.0) >= 0.02:
        ff_exe = Path(_scripts_dir) / "ffmpeg.exe"
        ff_cmd = str(ff_exe) if ff_exe.exists() else "ffmpeg"
        tmp_spd = wav_path + ".spd.wav"
        clamped = max(0.5, min(2.0, float(speed)))
        res = subprocess.run(
            [ff_cmd, "-y", "-i", wav_path, "-af", f"atempo={clamped:.3f}", "-ar", str(_SAMPLE_RATE), tmp_spd],
            capture_output=True
        )
        if res.returncode == 0 and os.path.exists(tmp_spd):
            os.replace(tmp_spd, wav_path)

    audio, sr = sf.read(wav_path)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    n = len(audio)
    if n > int(sr * 0.08):
        fi = min(int(sr * fade_in_ms / 1000.0), n // 4)
        fo = min(int(sr * fade_out_ms / 1000.0), n // 4)
        if fi > 0:
            audio[:fi] *= np.linspace(0.0, 1.0, fi, dtype=audio.dtype)
        if fo > 0:
            audio[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=audio.dtype)
        pad = np.zeros(int(sr * pad_ms / 1000.0), dtype=audio.dtype)
        audio = np.concatenate([audio, pad])
        sf.write(wav_path, audio, sr)


class VoxCPMHandler(BaseHTTPRequestHandler):
    def _send_cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(200)
        self._send_cors()
        self.end_headers()

    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self._send_cors()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            gpu_info = "CPU"
            try:
                import torch
                if torch.cuda.is_available():
                    gpu_info = torch.cuda.get_device_name(0)
            except Exception:
                pass
            resp = {
                "status": "ok",
                "ready": True,
                "loaded": _VOX_MODEL is not None,
                "error": _LOAD_ERROR,
                "device": _DEVICE,
                "gpu": gpu_info,
                "model": "openbmb/VoxCPM2",
                "sample_rate": _SAMPLE_RATE,
                "voices": [f.name for f in sorted(list(VOICES_DIR.glob("*.wav")) + list(VOICES_DIR.glob("*.mp3")))]
            }
            self.wfile.write(json.dumps(resp).encode("utf-8"))
            return

        self.send_response(200)
        self._send_cors()
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OpenBMB VoxCPM2 Studio Storytelling Server OK")

    def do_POST(self):
        if self.path == "/unload":
            unload_vox_model()
            self.send_response(200)
            self._send_cors()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "unloaded"}')
            return

        if self.path == "/synthesize":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode("utf-8")
            try:
                import soundfile as sf
                data = json.loads(body)
                raw_text = data.get("text", "").strip()
                voice_name = data.get("voice", "")
                style_instruction = data.get("style_prompt", "").strip()
                cfg_value = float(data.get("cfg_value", 2.0))
                timesteps = int(data.get("inference_timesteps", 12))
                speed = float(data.get("speed", 1.0))
                use_ultimate_clone = bool(data.get("ultimate_clone", False))

                if not raw_text:
                    self.send_response(400)
                    self._send_cors()
                    self.end_headers()
                    self.wfile.write(b'{"error": "Empty text"}')
                    return

                speaker_wav = None
                if voice_name and voice_name != "voice_design_only":
                    cand = VOICES_DIR / voice_name
                    if cand.exists():
                        speaker_wav = str(cand)

                model = get_vox_model()

                # В VoxCPM 2 управляющая инструкция подачи передается в скобках перед текстом:
                # "(calm deep storytelling voice)Текст..." при отсутствии prompt_wav_path
                final_text = raw_text
                if style_instruction and not use_ultimate_clone:
                    final_text = f"({style_instruction}){raw_text}"

                gen_kwargs = {
                    "text": final_text,
                    "cfg_value": cfg_value,
                    "inference_timesteps": timesteps,
                    "max_len": int(data.get("max_len", 850)),
                    "denoise": False,
                }

                if speaker_wav:
                    gen_kwargs["reference_wav_path"] = speaker_wav
                    if use_ultimate_clone:
                        ref_txt = data.get("ref_text") or get_ref_text(speaker_wav)
                        if ref_txt:
                            gen_kwargs["prompt_wav_path"] = speaker_wav
                            gen_kwargs["prompt_text"] = ref_txt

                wav = model.generate(**gen_kwargs)
                try:
                    import torch
                    if torch.cuda.is_available():
                        torch.cuda.empty_cache()
                except Exception:
                    pass

                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                    tmp_out = tf.name

                try:
                    sf.write(tmp_out, wav, _SAMPLE_RATE)
                    polish_and_speed_wav(tmp_out, speed=speed)
                    audio_bytes = Path(tmp_out).read_bytes()
                    audio_b64 = base64.b64encode(audio_bytes).decode("utf-8")

                    self.send_response(200)
                    self._send_cors()
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({
                        "status": "success",
                        "engine": "voxcpm2_48khz",
                        "sample_rate": _SAMPLE_RATE,
                        "audio_base64": audio_b64,
                        "bytes_count": len(audio_bytes)
                    }).encode("utf-8"))
                finally:
                    if os.path.exists(tmp_out):
                        try:
                            os.remove(tmp_out)
                        except Exception:
                            pass

            except Exception as e:
                import traceback
                traceback.print_exc()
                self.send_response(500)
                self._send_cors()
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
            return

        self.send_response(404)
        self.end_headers()


def run_server(port: int = 8021, preload: bool = False):
    print("=" * 64)
    print("  🌟 OPENBMB VOXCPM 2 STUDIO SERVER (48 kHz Storytelling)")
    print(f"  📍 Порт: http://127.0.0.1:{port}")
    print("  📁 Голоса:", VOICES_DIR)
    print("=" * 64)

    if preload:
        try:
            get_vox_model()
        except Exception as e:
            print(f"[!] Предзагрузка отложена до первого запроса: {e}")

    httpd = HTTPServer(("127.0.0.1", port), VoxCPMHandler)
    print(f"[+] Сервер VoxCPM 2 готов к работе на http://127.0.0.1:{port}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[*] Сервер VoxCPM 2 остановлен.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="OpenBMB VoxCPM 2 Studio Server")
    parser.add_argument("--port", type=int, default=8021)
    parser.add_argument("--preload", action="store_true", help="Сразу загрузить веса в VRAM при старте")
    args = parser.parse_args()
    run_server(args.port, preload=args.preload)
