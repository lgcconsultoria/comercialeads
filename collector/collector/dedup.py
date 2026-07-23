"""Deduplicação e pré-filtragem da listagem (funções puras, sem rede).

A dedup por ``numero_controle_pncp`` acontece na busca; aqui ficam os filtros
que reduzem o volume ANTES do enriquecimento caro (detalhe/itens/PDF), aplicados
sobre os campos que já vêm na listagem: UF, faixa de valor e recência.

Contratos "irmãos" da mesma ata são contratos distintos de fato (dedup por
controle os mantém), mas :func:`marcar_irmaos` sinaliza a origem comum.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .textutil import norm


def dedupe_por_controle(items: list[dict]) -> list[dict]:
    vistos, saida = set(), []
    for it in items:
        k = it.get("numero_controle_pncp")
        if k and k not in vistos:
            vistos.add(k)
            saida.append(it)
    return saida


def _data(s):
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def filtrar_listagem(items: list[dict], perfil: dict, hoje: date | None = None) -> list[dict]:
    """Aplica os filtros baratos do perfil sobre a listagem crua.

    Perfil (colunas de ``perfis_captacao``): ``uf`` (lista), ``valor_min``,
    ``valor_max``, ``objeto_regex`` (fino), ``dias_janela`` (recência por
    ``data_assinatura``). ``data_assinatura`` fina continua sendo filtrada no
    Postgres pela API (M2); aqui ``dias_janela`` só limita o custo da coleta.
    """
    hoje = hoje or date.today()
    ufs = {u.upper() for u in (perfil.get("uf") or []) if u}
    vmin = perfil.get("valor_min")
    vmax = perfil.get("valor_max")
    dias = perfil.get("dias_janela")
    regex = perfil.get("objeto_regex")
    rx = re.compile(regex, re.I) if regex else None
    corte = hoje - timedelta(days=int(dias)) if dias else None

    saida = []
    for it in items:
        uf = (it.get("uf") or "").upper()
        if ufs and uf not in ufs:
            continue
        vg = it.get("valor_global")
        if vg is not None:
            try:
                vg = float(vg)
                if vmin is not None and vg < float(vmin):
                    continue
                if vmax is not None and vg > float(vmax):
                    continue
            except (TypeError, ValueError):
                pass
        if corte:
            d = _data(it.get("data_assinatura"))
            if d and d < corte:
                continue
        if rx and not rx.search(norm(it.get("description") or "")):
            continue
        saida.append(it)
    return saida


def marcar_irmaos(contratos: list[dict]) -> list[dict]:
    """Anota quantos contratos compartilham (órgão, objeto, valor) — ata comum."""
    grupos: dict[tuple, list[dict]] = {}
    for c in contratos:
        chave = (
            (c.get("orgao") or {}).get("cnpj"),
            norm((c.get("objeto") or ""))[:60],
            c.get("valor_global"),
        )
        grupos.setdefault(chave, []).append(c)
    for g in grupos.values():
        for c in g:
            c["contratos_irmaos"] = len(g)
    return contratos
