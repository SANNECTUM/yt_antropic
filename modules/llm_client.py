import socket
from typing import Optional, List
import httpx
from google import genai
from google.genai import types as genai_types
import config


def _make_http_client() -> httpx.Client:
    """Создаёт httpx.Client с SOCKS5 прокси (xray :10808) если доступен,
    иначе без системного прокси (trust_env=False), чтобы избежать зависания
    на HTTP-прокси :10809, который не работает с Gemini API.
    Таймаут увеличен до 90 сек для генерации длинных сценариев и списков."""
    try:
        s = socket.socket()
        s.settimeout(0.3)
        reachable = s.connect_ex(("127.0.0.1", 10808)) == 0
        s.close()
    except Exception:
        reachable = False

    timeout_config = httpx.Timeout(90.0, connect=15.0)
    if reachable:
        return httpx.Client(proxy="socks5://127.0.0.1:10808", timeout=timeout_config)
    else:
        return httpx.Client(trust_env=False, timeout=timeout_config)


class GeminiClient:
    def __init__(self, model_name: Optional[str] = None):
        api_key = config.GEMINI_API_KEY
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY не найден! Укажите его в файле .env (получите бесплатно: https://aistudio.google.com/)"
            )
        self.primary_model = model_name or config.DEFAULT_GEMINI_MODEL

        # Используем кастомный httpx.Client: SOCKS5 если xray запущен, иначе без системного прокси
        http_client = _make_http_client()
        self.client = genai.Client(
            api_key=api_key,
            http_options={"httpx_client": http_client}
        )

        # Основная модель — Gemini 4 Hydrogen; при 503/лимитах сразу переключаемся на рабочие модели 3-го поколения
        self.fallback_models = [
            self.primary_model,
            "gemini-4-hydrogen",
            "gemini-3.6-flash",
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",
            "gemini-3-flash-preview",
        ]
        # Убираем дубликаты
        seen = set()
        self.ordered_models = []
        for m in self.fallback_models:
            if m and m not in seen:
                seen.add(m)
                self.ordered_models.append(m)

    def generate(self, prompt: str, system_prompt: Optional[str] = None, temperature: float = 0.7) -> str:
        config_params = {}
        if system_prompt:
            config_params["system_instruction"] = system_prompt
        if temperature is not None:
            config_params["temperature"] = temperature

        gen_config = genai_types.GenerateContentConfig(**config_params) if config_params else None

        import time
        last_error = None
        for model in self.ordered_models:
            for attempt in range(3):
                try:
                    response = self.client.models.generate_content(
                        model=model,
                        contents=prompt,
                        config=gen_config
                    )
                    if response:
                        if response.text:
                            return response.text
                        # Проверяем, не заблокирован ли контент фильтрами безопасности Google
                        block_reason = getattr(getattr(response, "prompt_feedback", None), "block_reason", None)
                        if block_reason:
                            raise ValueError(
                                f"Контент заблокирован фильтрами безопасности Google Gemini ({block_reason}). "
                                f"Смягчите формулировки в исходных материалах."
                            )
                except Exception as e:
                    last_error = e
                    err_msg = str(e)
                    err_low = err_msg.lower()
                    if "location is not supported" in err_low or "failed_precondition" in err_low:
                        raise RuntimeError(
                            "❌ Ошибка региона Google AI Studio: 'User location is not supported'.\n"
                            "👉 Включите VPN или локальный прокси (xray/v2ray на порту 10808)."
                        )
                    # Временные сетевые обрывы (Server disconnected, RemoteProtocolError, таймауты, WinError 10060) — переподключаем клиент и повторяем
                    is_transient_net = isinstance(e, (httpx.TimeoutException, httpx.TransportError)) or any(
                        k in err_low for k in [
                            "server disconnected", "remoteprotocol", "connection", "reset",
                            "readerror", "eof", "timed out", "timeout", "10060", "10054",
                            "соединен", "500", "502", "503", "504", "unavailable"
                        ]
                    )
                    if is_transient_net:
                        is_overload = ("503" in err_msg or "unavailable" in err_low or "demand" in err_low)
                        # При 503 (перегрузка модели) делаем максимум 1 короткий повтор и сразу уходим на следующую модель
                        max_retries = 1 if is_overload else 2
                        if attempt < max_retries:
                            try:
                                self.client = genai.Client(
                                    api_key=config.GEMINI_API_KEY,
                                    http_options={"httpx_client": _make_http_client()}
                                )
                            except Exception:
                                pass
                            time.sleep(2.0 * (attempt + 1))
                            continue
                        break  # переходим к следующей модели
                    # Если 404 или 429 — сразу пробуем следующую модель
                    if any(code in err_msg for code in ["429", "RESOURCE_EXHAUSTED", "demand", "404", "NOT_FOUND"]):
                        break
                    raise last_error

        if last_error:
            if isinstance(last_error, (httpx.ConnectTimeout, httpx.ConnectError)) or "10060" in str(last_error):
                raise RuntimeError(
                    "❌ Не удалось подключиться к Google Gemini API (таймаут соединения WinError 10060).\n"
                    "👉 Проверь, что включён VPN или локальный прокси xray/v2ray (порт 10808 сейчас не отвечает), "
                    "и повтори генерацию — уже готовые главы сохранятся."
                ) from last_error
            raise last_error
        return ""
