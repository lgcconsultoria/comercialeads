"""Estágio 2 — enriquecimento: contrato → fornecedor → compra → itens → PDF.

Porta de ``reference-code/pncp_busca.py`` (``enriquecer`` / ``melhores_itens``),
generalizado para o produto de leads. O que importa por contrato (doc 04): o
identificador, objeto, valores, datas, UF, **CNPJ + razão social da empresa** (do
detalhe — a busca não traz), órgão, PDF e link do portal. Valor unitário/nº de
unidades são opcionais e só entram quando o perfil liga ``analisar_pdf``.

Devolve um dict "achatado" pronto para o ``db.upsert_contrato``.
"""
from __future__ import annotations

from datetime import datetime

from . import pdf_reader
from .http import get_json
from .pncp_client import BASE_API, BASE_PORTAL, parse_controle


def _data(s):
    """'2025-02-28T00:00:00' | '2025-02-28' -> date | None."""
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def _meses_vigencia(ini, fim) -> int | None:
    """Meses entre as datas de vigência. NÃO usar numeroParcelas (muitos órgãos
    lançam 1) — as datas são a fonte confiável (doc 04 §4)."""
    di, df = _data(ini), _data(fim)
    if not di or not df:
        return None
    return max(1, round((df - di).days / 30.44))


def _itens_compra(nc_compra: str) -> list[dict]:
    """Itens da compra/licitação vinculada, mapeados para ``contrato_itens``."""
    cnpj, seq, ano = parse_controle(nc_compra)
    if not cnpj:
        return []
    itens = get_json(f"{BASE_API}/orgaos/{cnpj}/compras/{ano}/{seq}/itens") or []
    saida = []
    for it in itens:
        qtd = it.get("quantidade")
        vu = it.get("valorUnitarioEstimado")
        vt = it.get("valorTotal")
        if vt is None and qtd and vu:
            try:
                vt = float(qtd) * float(vu)
            except (TypeError, ValueError):
                vt = None
        saida.append({
            "numero_item": it.get("numeroItem"),
            "descricao": it.get("descricao"),
            "unidade": it.get("unidadeMedida"),
            "quantidade": qtd,
            "valor_unitario": vu,
            "valor_total": vt,
        })
    return saida


def enriquecer(item: dict, analisar_pdf: bool = False) -> dict | None:
    """Enriquece um item de listagem. Retorna o contrato achatado ou ``None`` se
    o ``numero_controle_pncp`` for inválido."""
    nc = item.get("numero_controle_pncp")
    cnpj_orgao, seq, ano = parse_controle(nc)
    if not cnpj_orgao:
        return None

    det = get_json(f"{BASE_API}/orgaos/{cnpj_orgao}/contratos/{ano}/{seq}") or {}
    arqs = get_json(f"{BASE_API}/orgaos/{cnpj_orgao}/contratos/{ano}/{seq}/arquivos") or []
    pdfs = [a.get("url") for a in arqs if isinstance(a, dict) and a.get("url")]

    itens = []
    nc_compra = det.get("numeroControlePncpCompra")
    if nc_compra:
        itens = _itens_compra(nc_compra)

    meses = _meses_vigencia(item.get("data_inicio_vigencia"), item.get("data_fim_vigencia"))
    valor_global = det.get("valorGlobal") or item.get("valor_global")
    parcela = det.get("valorParcela")

    contrato = {
        "numero_controle_pncp": nc,
        # --- órgão contratante (chave = CNPJ, extraído do controle) ---
        "orgao": {
            "cnpj": cnpj_orgao,
            "razao_social": item.get("orgao_nome"),
            "esfera": item.get("esfera_nome"),
            "uf": item.get("uf"),
            "municipio": item.get("municipio_nome"),
        },
        # --- empresa contratada (o LEAD) — só vem no detalhe ---
        "empresa": {
            "cnpj": det.get("niFornecedor"),
            "razao_social": det.get("nomeRazaoSocialFornecedor"),
            "uf": item.get("uf"),
            "municipio": item.get("municipio_nome"),
        },
        # --- contrato ---
        "numero_contrato": item.get("title") or det.get("numeroContratoEmpenho"),
        "objeto": item.get("description") or det.get("objetoContrato"),
        "modalidade": item.get("modalidade_licitacao_nome"),
        "esfera": item.get("esfera_nome"),
        "uf": item.get("uf"),
        "municipio": item.get("municipio_nome"),
        "valor_global": _f(valor_global),
        "valor_parcela": _f(parcela),
        "numero_parcelas": det.get("numeroParcelas"),
        "data_assinatura": _data(item.get("data_assinatura")),
        "data_inicio_vigencia": _data(item.get("data_inicio_vigencia")),
        "data_fim_vigencia": _data(item.get("data_fim_vigencia")),
        "meses_vigencia": meses,  # auxiliar (não é coluna) — usado na análise de PDF
        "pdf_principal": pdfs[0] if pdfs else None,
        "url_portal": f"{BASE_PORTAL}/{cnpj_orgao}/{ano}/{seq}",
        "itens": itens,
        "raw": {"listagem": item, "detalhe": det},
    }

    # --- análise de PDF (opcional, cara) — só quando o perfil pede ---
    if analisar_pdf and contrato["pdf_principal"]:
        contrato.update(pdf_reader.analisar(contrato))

    return contrato


def _f(v):
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
