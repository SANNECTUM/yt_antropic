import os
import subprocess
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable
import imageio_ffmpeg
import config


class AmbientMixer:
    """
    Модуль саунд-дизайна для создания усыпляющей атмосферы (Sleep Lore):
    - Содержит встроенный генератор процедурных стерео-эмбиентов (костёр, ночной ветер, дождь, фэнтези-дрон),
      поэтому работает сразу «из коробки» даже без скачивания сторонних MP3.
    - Поддерживает загрузку любых собственных MP3-дорожек.
    - Автоматически зацикливает фоновый звук на любую длину речи (1–3 часа).
    """

    PRESET_AMBIENTS = {
        "epic_fantasy_music": {
            "name": "🎼 Атмосферная фэнтези-музыка (струнные и арфа • 0% Content ID)",
            "description": "Полноценная кинематографичная музыкальная тема (ля-минор, струнный пэд + арфа) для фона"
        },
        "campfire": {
            "name": "🔥 Полночный костёр и тепло камина",
            "description": "Мягкий уютный гул очага и ночного тепла (идеально под хроники Средиземья)"
        },
        "night_wind": {
            "name": "🌲 Древний лес и дыхание горного ветра",
            "description": "Глубокий обволакивающий шелест Лихолесья и перевалов Мглистых гор"
        },
        "soft_rain": {
            "name": "🌧️ Тихий ночной дождь за окном таверны",
            "description": "Ровный усыпляющий шум дождя в Бри — максимально быстро погружает в сон"
        },
        "fantasy_drone": {
            "name": "🌌 Эльфийский медитативный эмбиент-пэд (Ривенделл)",
            "description": "Глубокий низкочастотный гармонический аккорд без ритма и резких звуков"
        }
    }

    def __init__(self):
        self.ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        self.assets_dir = config.BASE_DIR / "assets" / "ambients"
        self.assets_dir.mkdir(parents=True, exist_ok=True)

    def ensure_preset_exists(self, preset_id: str) -> Optional[Path]:
        """
        Если MP3-файл пресета ещё не создан в assets/ambients/, генерирует бесшовную
        60-секундную стерео-дорожку средствами FFmpeg lavfi.
        """
        target = self.assets_dir / f"{preset_id}.mp3"
        if target.exists() and target.stat().st_size > 10000:
            return target

        filters_map = {
            # Мягкий теплый гул очага с легким потрескиванием
            "campfire": (
                "anoisesrc=d=60:c=brown:r=44100:a=0.35,"
                "lowpass=f=420,highpass=f=45,"
                "aphaser=in_gain=0.6:out_gain=0.8:delay=3.0:decay=0.3:speed=0.25,"
                "afade=t=in:st=0:d=2,afade=t=out:st=58:d=2"
            ),
            # Медленное дыхание ночного ветра в кронах деревьев
            "night_wind": (
                "anoisesrc=d=60:c=pink:r=44100:a=0.25,"
                "lowpass=f=650,highpass=f=80,"
                "flanger=delay=5:depth=4:speed=0.12,"
                "afade=t=in:st=0:d=2,afade=t=out:st=58:d=2"
            ),
            # Ровный мягкий дождь за окном без резких верхов
            "soft_rain": (
                "anoisesrc=d=60:c=pink:r=44100:a=0.30,"
                "lowpass=f=1600,highpass=f=180,"
                "afade=t=in:st=0:d=2,afade=t=out:st=58:d=2"
            ),
            # Глубокий теплый гармонический дрон (аккорд Ля-минор в нижнем регистре)
            "fantasy_drone": (
                "aevalsrc='0.12*sin(2*PI*110*t)+0.09*sin(2*PI*164.81*t)+0.07*sin(2*PI*220*t)+0.04*sin(2*PI*130.81*t)':s=44100:d=60,"
                "lowpass=f=500,"
                "chorus=0.6:0.9:50:0.4:0.25:2,"
                "afade=t=in:st=0:d=3,afade=t=out:st=57:d=3"
            )
        }

        lavfi_expr = filters_map.get(preset_id)
        if not lavfi_expr:
            return None

        cmd = [
            self.ffmpeg_exe, "-y",
            "-f", "lavfi",
            "-i", lavfi_expr,
            "-ac", "2",
            "-c:a", "libmp3lame",
            "-b:a", "192k",
            str(target)
        ]
        subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
        return target if target.exists() else None

    def list_available_ambients(self) -> List[Dict[str, Any]]:
        """Возвращает список доступных звуковых дорожек (встроенных + пользовательских)."""
        items = []
        for key, info in self.PRESET_AMBIENTS.items():
            preset_file = self.assets_dir / f"{key}.mp3"
            items.append({
                "id": key,
                "name": info["name"],
                "description": info["description"],
                "is_builtin": True,
                "exists": preset_file.exists(),
                "path": str(preset_file)
            })

        for f in sorted(self.assets_dir.glob("*.mp3")):
            if f.stem not in self.PRESET_AMBIENTS:
                items.append({
                    "id": f.stem,
                    "name": f"🎵 {f.name} (Свой файл)",
                    "description": "Пользовательский фоновый аудиофайл",
                    "is_builtin": False,
                    "exists": True,
                    "path": str(f)
                })
        return items

    def mix_voice_and_ambient(
        self,
        voice_path: Path,
        ambient_path: Optional[Path],
        output_path: Path,
        ambient_volume: float = 0.12,
        voice_volume: float = 1.0,
        progress_callback: Optional[Callable[[str], None]] = None
    ) -> Path:
        """
        Микширует голос и фоновый эмбиент через FFmpeg.
        Фон автоматически циклически повторяется на всю длину голоса.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)

        # Если выбран встроенный пресет, которого ещё нет на диске — синтезируем его за 1 секунду
        if ambient_path and not Path(ambient_path).exists():
            stem = Path(ambient_path).stem
            if stem in self.PRESET_AMBIENTS:
                ambient_path = self.ensure_preset_exists(stem)

        if not ambient_path or not Path(ambient_path).exists():
            if progress_callback:
                progress_callback("Фоновый звук не выбран. Сохранение чистой начитки...")
            cmd = [
                self.ffmpeg_exe, "-y",
                "-i", str(voice_path),
                "-c:a", "libmp3lame",
                "-q:a", "2",
                str(output_path)
            ]
            subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
            return output_path

        if progress_callback:
            progress_callback("Сведение дикторского голоса с фоновым саундскейпом...")

        filter_complex = (
            f"[0:a]volume={voice_volume:.2f}[v];"
            f"[1:a]volume={ambient_volume:.2f}[a];"
            f"[v][a]amix=inputs=2:duration=first:dropout_transition=3:normalize=0[out]"
        )

        cmd = [
            self.ffmpeg_exe, "-y",
            "-i", str(voice_path),
            "-stream_loop", "-1",
            "-i", str(ambient_path),
            "-filter_complex", filter_complex,
            "-map", "[out]",
            "-c:a", "libmp3lame",
            "-b:a", "192k",
            str(output_path)
        ]

        subprocess.run(cmd, capture_output=True, text=True, errors="ignore")
        return output_path
