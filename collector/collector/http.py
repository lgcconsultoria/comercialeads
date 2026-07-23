"""HTTP com cache em disco, retry e backoff.

Portado de ``reference-code/pncp_busca.py`` (função ``get_json``). Mudanças:
  * usa ``requests`` (respeita HTTPS_PROXY/HTTP_PROXY automaticamente);
  * diretório de cache configurável via ``settings.cache_dir``;
  * 204/404/400 tratados como "sem conteúdo" (None), não como falha fatal
    (doc 04 §10 — educação com a API).

O cache por URL é o que torna a coleta diária idempotente e barata: rodar duas
vezes no mesmo dia não rechama a API.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any

import requests

from .config import settings

_UA = "Mozilla/5.0 (compatible; PNCP-LeadCapture/1.0; +https://pncp.gov.br)"
_HEADERS = {"Accept": "application/json", "User-Agent": _UA}


def _cache_path(url: str) -> str:
    os.makedirs(settings.cache_dir, exist_ok=True)
    return os.path.join(settings.cache_dir, hashlib.sha1(url.encode()).hexdigest() + ".json")


def get_json(url: str, tentativas: int = 3, use_cache: bool = True) -> Any:
    """GET com cache em disco. Retorna ``None`` em 204/404/400/erro definitivo.

    ``None`` também é cacheado (para não rebater endpoints que não existem).
    Lista vazia (``[]``) é cacheada como conteúdo legítimo.
    """
    cp = _cache_path(url)
    if use_cache and os.path.exists(cp):
        try:
            with open(cp, encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass  # cache corrompido -> refaz

    for i in range(tentativas):
        try:
            r = requests.get(url, headers=_HEADERS, timeout=settings.request_timeout)
            if r.status_code in (204, 404, 400):
                _write_cache(cp, None)
                return None
            r.raise_for_status()
            raw = r.text.strip()
            data = r.json() if raw else []
            _write_cache(cp, data)
            return data
        except requests.HTTPError:
            time.sleep(1.5 * (i + 1))  # 5xx e afins -> backoff e tenta de novo
        except requests.RequestException:
            time.sleep(1.5 * (i + 1))
    return None


def _write_cache(path: str, data: Any) -> None:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except OSError:
        pass  # cache é otimização; falhar aqui não pode derrubar a coleta
