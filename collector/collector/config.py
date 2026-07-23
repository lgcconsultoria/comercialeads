"""Configuração do coletor — lê variáveis de ambiente (.env).

Regra do CLAUDE.md §6.4: segredos ficam fora do git. Este módulo é a única
porta de entrada de configuração. Nada de constante hardcoded espalhada pelo
código (o `reference-code/` tinha `PISO_UNITARIO`, `TERMOS`, etc. no topo do
arquivo — no produto isso vira **perfil de captação**, ver `perfis_captacao`).
"""
from __future__ import annotations

import os
from dataclasses import dataclass

try:  # carregamento opcional de .env (dev). Em CI as vars já vêm do ambiente.
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv é opcional
    pass


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # ---- Supabase (o coletor usa a service_role; NUNCA expor no browser) ----
    supabase_url: str = os.environ.get("SUPABASE_URL", "")
    supabase_service_role: str = os.environ.get("SUPABASE_SERVICE_ROLE", "")

    # ---- Coletor ----
    cache_dir: str = os.environ.get("PNCP_CACHE", "./.cache")
    workers: int = _int("COLETOR_WORKERS", 10)
    # concorrência da busca é menor de propósito: educação com a API (doc 04 §10)
    search_workers: int = _int("COLETOR_SEARCH_WORKERS", 6)
    request_timeout: int = _int("COLETOR_TIMEOUT", 45)

    def require_supabase(self) -> None:
        """Falha cedo e com mensagem clara se faltar credencial de escrita."""
        faltando = [
            n
            for n, v in (
                ("SUPABASE_URL", self.supabase_url),
                ("SUPABASE_SERVICE_ROLE", self.supabase_service_role),
            )
            if not v
        ]
        if faltando:
            raise RuntimeError(
                "Faltam variáveis de ambiente para gravar no Supabase: "
                + ", ".join(faltando)
                + ". Preencha o .env (veja .env.example) ou os secrets do CI."
            )


settings = Settings()
