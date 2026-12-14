import json
import ssl
import time
from http.client import HTTPException
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from uuid import uuid4

from django.conf import settings

OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
COMPLETIONS_URL = "https://api.giga.chat/v1/chat/completions"


class GigaChatError(Exception):
    messages = {
        "configuration": "Сервис анализа не настроен. Обратитесь к администратору.",
        "authorization": "Сервис анализа отклонил авторизацию. Обратитесь к администратору.",
        "quota": "GigaChat отклонил генерацию (HTTP 402). Проверьте доступ к модели в проекте GigaChat.",
        "limit": "Слишком много запросов к сервису анализа. Попробуйте позже.",
        "timeout": "Сервис анализа не ответил вовремя. Попробуйте ещё раз.",
        "tls": "Не удалось подтвердить защищённое соединение с сервисом анализа.",
        "network": "Сервис анализа временно недоступен. Попробуйте позже.",
        "response": "Сервис анализа вернул некорректный ответ. Попробуйте ещё раз.",
    }

    def __init__(self, code, status=None):
        self.code = code
        self.status = status
        super().__init__(self.messages[code])


class InvalidCompletion(GigaChatError):
    """Only locally defined reason codes may be used in diagnostic logs."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__("response")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GigaChatClient:
    def __init__(self):
        self._lock = Lock()
        self._token = ""
        self._expires_at = 0

    def _request(self, url, *, data, headers, timeout):
        try:
            context = ssl.create_default_context()
            if settings.GIGACHAT_CA_FILE:
                context.load_verify_locations(cafile=settings.GIGACHAT_CA_FILE)
        except OSError:
            raise GigaChatError("tls") from None
        opener = build_opener(HTTPSHandler(context=context), NoRedirect())
        request = Request(
            url, data=data, headers={"Accept": "application/json", "User-Agent": "SmartMatch", **headers},
            method="POST",
        )
        try:
            with opener.open(request, timeout=timeout) as response:
                payload = response.read(256_001)
            if len(payload) > 256_000:
                if url == COMPLETIONS_URL:
                    raise InvalidCompletion("completion_too_large")
                raise GigaChatError("response")
            return json.loads(payload)
        except HTTPError as error:
            status = error.code
            error.close()
            code = {401: "authorization", 403: "authorization", 402: "quota", 429: "limit",
                    408: "timeout", 504: "timeout"}.get(status, "network" if status >= 500 else "response")
            raise GigaChatError(code, status) from None
        except URLError as error:
            if isinstance(error.reason, ssl.SSLError):
                raise GigaChatError("tls") from None
            if isinstance(error.reason, TimeoutError):
                raise GigaChatError("timeout") from None
            raise GigaChatError("network") from None
        except TimeoutError:
            raise GigaChatError("timeout") from None
        except ssl.SSLError:
            raise GigaChatError("tls") from None
        except (OSError, HTTPException):
            raise GigaChatError("network") from None
        except (ValueError, RecursionError):
            if url == COMPLETIONS_URL:
                raise InvalidCompletion("completion_json") from None
            raise GigaChatError("response") from None

    def _access_token(self, rejected_token=None):
        with self._lock:
            if self._token and self._token != rejected_token and time.time() + 30 < self._expires_at:
                return self._token
            credentials = settings.GIGACHAT_CREDENTIALS.removeprefix("Basic ").strip()
            if not credentials or not credentials.isascii() or any(c.isspace() for c in credentials):
                raise GigaChatError("configuration")
            payload = self._request(
                OAUTH_URL,
                data=urlencode({"scope": settings.GIGACHAT_SCOPE}).encode(),
                headers={"Authorization": f"Basic {credentials}", "RqUID": str(uuid4()),
                         "Content-Type": "application/x-www-form-urlencoded"},
                timeout=12,
            )
            if not isinstance(payload, dict):
                raise GigaChatError("response")
            token, expires = payload.get("access_token"), payload.get("expires_at")
            if not isinstance(token, str) or not token or any(c.isspace() for c in token) or type(expires) is not int:
                raise GigaChatError("response")
            if expires >= 10**12:
                expires /= 1000
            if expires <= time.time():
                raise GigaChatError("response")
            self._token, self._expires_at = token, expires
            return token

    def complete(self, system_prompt, documents):
        body = json.dumps({
            "model": settings.GIGACHAT_MODEL,
            "temperature": 0.1,
            "max_tokens": 4096,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(documents, ensure_ascii=False)},
            ],
        }, ensure_ascii=False).encode("utf-8")
        token = self._access_token()
        for attempt in range(2):
            try:
                payload = self._request(
                    COMPLETIONS_URL, data=body,
                    headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                    timeout=60,
                )
                break
            except GigaChatError as error:
                if error.status != 401 or attempt:
                    raise
                token = self._access_token(rejected_token=token)
        try:
            choice = payload["choices"][0]
            content = choice["message"]["content"]
            finished = choice["finish_reason"] == "stop"
        except (IndexError, KeyError, TypeError, ValueError):
            raise InvalidCompletion("completion_schema") from None
        if not finished or not isinstance(content, str):
            raise InvalidCompletion("incomplete_completion")
        return content


client = GigaChatClient()
