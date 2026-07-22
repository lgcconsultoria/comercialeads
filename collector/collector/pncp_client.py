"""Estágio 1 — busca no PNCP (multi-termo + paginação + dedup).

Porta de ``reference-code/pncp_busca.py`` (``buscar_termo`` / ``estagio_busca``),
generalizado: os termos e filtros vêm de um **perfil de captação**, não de
constantes no topo do arquivo.

A listagem de busca do PNCP **não traz o CNPJ da empresa contratada** — isso só
sai no detalhe do contrato (ver ``enrich.py``). Aqui só coletamos e deduplicamos
os itens de listagem por ``numero_controle_pncp`` (doc 04).
"""
from __future__ import annotations

import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Iterable

from .config import settings
from .http import get_json

BASE_SEARCH = "https://pncp.gov.br/api/search/"
BASE_API = "https://pncp.gov.br/api/pncp/v1"
BASE_PORTAL = "https://pncp.gov.br/app/contratos"


def buscar_termo(termo: str, status: str = "vigente", max_paginas: int = 25) -> list[dict]:
    """Pagina a busca do PNCP para um termo. Retorna a lista de itens crus.

    ``status`` vazio traz todos (inclusive não vigentes); 'vigente' filtra na
    origem. O filtro de **data de assinatura** NÃO é aplicado aqui de propósito:
    a busca do PNCP não o expõe de forma confiável, então capturamos tudo e
    filtramos no Postgres (doc 04, tabela de filtros).
    """
    achados: list[dict] = []
    pagina = 1
    while pagina <= max_paginas:
        params = {
            "q": termo,
            "tipos_documento": "contrato",
            "ordenacao": "-data",
            "pagina": pagina,
            "tam_pagina": 50,
        }
        if status:
            params["status"] = status
        qs = urllib.parse.urlencode(params)
        data = get_json(f"{BASE_SEARCH}?{qs}")
        if not data or not data.get("items"):
            break
        achados.extend(data["items"])
        total = data.get("total", 0)
        if pagina * 50 >= total:
            break
        pagina += 1
    return achados


def buscar_perfil(termos: Iterable[str], status: str = "vigente") -> list[dict]:
    """Roda todos os termos de um perfil em paralelo e deduplica por
    ``numero_controle_pncp``. Retorna a lista única de itens de listagem.
    """
    bruto: dict[str, dict] = {}
    termos = list(termos)
    with ThreadPoolExecutor(max_workers=settings.search_workers) as ex:
        futs = {ex.submit(buscar_termo, t, status): t for t in termos}
        for f in as_completed(futs):
            termo = futs[f]
            try:
                items = f.result()
            except Exception as e:  # um termo ruim não derruba os outros
                print(f"  ! erro na busca de '{termo}': {e}")
                continue
            for it in items:
                k = it.get("numero_controle_pncp")
                if k and k not in bruto:
                    bruto[k] = it
    return list(bruto.values())


def parse_controle(nc: str):
    """'11497013000134-1-000024/2025' -> (cnpj, seq, ano).

    O tipo (o '1' ou '2') indica compra(1)/contrato(2); não é retornado porque
    o consumidor sabe o que pediu. Retorna (None, None, None) se malformado.
    """
    try:
        esq, ano = nc.split("/")
        cnpj, _tipo, seq = esq.split("-")
        return cnpj, int(seq), int(ano)
    except (ValueError, AttributeError):
        return None, None, None
