"""Cliente mínimo compatível com o uso que a SheetBrain faz da OpenAI, só com a biblioteca
padrão (a rig não tem pip). Fala com um servidor llama.cpp local em ``base_url/chat/completions``.

A SheetBrain usa apenas ``client.chat.completions.create(model=, messages=)`` e lê
``resposta.choices[0].message.content``. É isso que se imita aqui — nada de streaming,
ferramentas ou tipos pesados.
"""
import http.client
import json
from urllib.parse import urlsplit


class RateLimitError(Exception):
    """Levantada quando o servidor devolve 429 (a SheetBrain apanha-a e repete)."""


class Message:
    def __init__(self, content, role="assistant"):
        self.content = content if isinstance(content, str) else ""
        self.role = role or "assistant"


class _Choice:
    def __init__(self, message):
        self.message = message


class _Response:
    def __init__(self, choices):
        self.choices = choices


def _as_dict(message):
    """Normaliza uma mensagem (dict ou objeto com role/content) para dict {role, content}."""
    if isinstance(message, dict):
        return message
    return {"role": getattr(message, "role", "assistant"), "content": getattr(message, "content", "")}


class _Completions:
    def __init__(self, client):
        self._client = client

    def create(self, model, messages, **kwargs):
        return self._client._post(model, messages, kwargs)


class _Chat:
    def __init__(self, client):
        self.completions = _Completions(client)


class LocalOpenAI:
    """Substituto do ``openai.OpenAI`` para falar com um llama-server local (sem dependências)."""

    def __init__(self, api_key="", base_url="", timeout=900):
        self.api_key = api_key or ""
        self.base_url = (base_url or "").rstrip("/")
        self.timeout = timeout or 900
        self.chat = _Chat(self)

    def _post(self, model, messages, kwargs):
        parsed = urlsplit(self.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise RuntimeError("base_url inválido para o modelo local: " + repr(self.base_url))
        payload = {
            "model": model,
            "messages": [_as_dict(m) for m in messages],
            "stream": False,
        }
        for passthrough in ("temperature", "max_tokens", "top_p"):
            if passthrough in kwargs and kwargs[passthrough] is not None:
                payload[passthrough] = kwargs[passthrough]
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        make = http.client.HTTPSConnection if parsed.scheme == "https" else http.client.HTTPConnection
        connection = make(parsed.hostname, port, timeout=self.timeout)
        try:
            connection.request("POST", (parsed.path or "") + "/chat/completions", body, headers)
            response = connection.getresponse()
            raw = response.read()
            if response.status == 429:
                raise RateLimitError(raw.decode("utf-8", "replace")[:300])
            if response.status >= 400:
                raise RuntimeError("HTTP %d do modelo local: %s" % (response.status, raw.decode("utf-8", "replace")[:300]))
            data = json.loads(raw.decode("utf-8", "replace"))
        finally:
            connection.close()
        choices = []
        for choice in data.get("choices", []) or []:
            message = choice.get("message", {}) or {}
            choices.append(_Choice(Message(message.get("content") or "", message.get("role") or "assistant")))
        if not choices:
            choices = [_Choice(Message(""))]
        return _Response(choices)
