"""Testes das funções puras do coletor (sem rede, sem Supabase).

Cobrem as armadilhas do doc 04 que dão para provar offline: parsing do controle,
moeda BR, dedup/filtragem por perfil e — o mais importante — a prova aritmética
do valor unitário (que rejeita o "unitário = lote inteiro" e a identidade trivial
n=1). Rode: `cd collector && python -m pytest -q`.
"""
from datetime import date

from collector.dedup import dedupe_por_controle, filtrar_listagem
from collector.enrich import _meses_vigencia
from collector.pdf_reader import (
    achar_n_unidades,
    achar_tabela_precos,
    reconciliar_com_global,
)
from collector.pncp_client import parse_controle
from collector.textutil import moeda_br, norm


# --------------------------------------------------------------- parse_controle
def test_parse_controle_ok():
    assert parse_controle("07616162000106-2-000390/2025") == ("07616162000106", 390, 2025)


def test_parse_controle_compra():
    assert parse_controle("11497013000134-1-000024/2025") == ("11497013000134", 24, 2025)


def test_parse_controle_malformado():
    assert parse_controle("lixo") == (None, None, None)
    assert parse_controle("") == (None, None, None)


# ------------------------------------------------------------------- moeda / norm
def test_moeda_br():
    assert moeda_br("1.234,56") == 1234.56
    assert moeda_br("15.000,00") == 15000.0
    assert moeda_br("507.600,00") == 507600.0
    assert moeda_br("xx") is None


def test_norm_sem_acento():
    assert norm("Locação de Veículos") == "Locacao de Veiculos"


# ------------------------------------------------------------------------- dedup
def test_dedupe_por_controle():
    items = [
        {"numero_controle_pncp": "A"},
        {"numero_controle_pncp": "A"},
        {"numero_controle_pncp": "B"},
    ]
    assert len(dedupe_por_controle(items)) == 2


def test_filtrar_por_uf_e_valor():
    hoje = date(2025, 3, 1)
    items = [
        {"numero_controle_pncp": "A", "uf": "SC", "valor_global": 300000, "data_assinatura": "2025-02-20"},
        {"numero_controle_pncp": "B", "uf": "RS", "valor_global": 300000, "data_assinatura": "2025-02-20"},
        {"numero_controle_pncp": "C", "uf": "SC", "valor_global": 50000, "data_assinatura": "2025-02-20"},
    ]
    perfil = {"uf": ["SC"], "valor_min": 200000}
    out = filtrar_listagem(items, perfil, hoje=hoje)
    assert [i["numero_controle_pncp"] for i in out] == ["A"]


def test_filtrar_por_janela_de_dias():
    hoje = date(2025, 3, 1)
    items = [
        {"numero_controle_pncp": "A", "uf": "SC", "data_assinatura": "2025-02-25"},  # dentro
        {"numero_controle_pncp": "B", "uf": "SC", "data_assinatura": "2024-01-01"},  # fora
    ]
    out = filtrar_listagem(items, {"dias_janela": 30}, hoje=hoje)
    assert [i["numero_controle_pncp"] for i in out] == ["A"]


def test_filtrar_objeto_regex():
    items = [
        {"numero_controle_pncp": "A", "description": "Locação de veículos 4x4"},
        {"numero_controle_pncp": "B", "description": "Aquisição de material de limpeza"},
    ]
    out = filtrar_listagem(items, {"objeto_regex": r"4\s?x\s?4"})
    assert [i["numero_controle_pncp"] for i in out] == ["A"]


# ---------------------------------------------------------------- meses_vigencia
def test_meses_vigencia():
    assert _meses_vigencia("2025-01-01", "2025-12-31") == 12
    assert _meses_vigencia("2025-01-01", None) is None


# ------------------------------------------------------ prova aritmética (doc 04)
def test_reconciliacao_prova_frota():
    # Caso Caucaia (doc 04 §8): 3 veíc × 12 meses × R$ 14.100 = R$ 507.600.
    texto = "valor unitário mensal por veículo de R$ 14.100,00 conforme tabela"
    hips = reconciliar_com_global(texto, valor_global=507600.0, meses=12)
    assert hips, "deveria achar ao menos 1 hipótese"
    assert hips[0]["unitario"] == 14100.0
    assert hips[0]["unidades"] == 3


def test_reconciliacao_rejeita_identidade_n1():
    # 507.600 ÷ 42.300 = 12 ; 12 ÷ 12 meses = 1 veículo -> identidade trivial, rejeita.
    texto = "mensalidade de R$ 42.300,00 por mês"
    hips = reconciliar_com_global(texto, valor_global=507600.0, meses=12)
    assert all(h["unidades"] >= 2 for h in hips)
    assert not any(h["unitario"] == 42300.0 for h in hips)


def test_tabela_forma_A_fecha_aritmetica():
    # qtd | meses | unitário | total  ->  1 × 12 × 15.000 = 180.000
    texto = "| 01 | 12 | R$ 15.000,00 | R$ 180.000,00 |"
    tab = achar_tabela_precos(texto)
    assert tab and tab[0]["mensal_por_unidade"] == 15000.0


def test_tabela_forma_A_descarta_conta_que_nao_fecha():
    texto = "| 01 | 12 | R$ 15.000,00 | R$ 999.999,00 |"  # 180.000 != 999.999
    assert achar_tabela_precos(texto) == []


def test_achar_n_unidades():
    n, ev = achar_n_unidades("o objeto compreende, sendo 03 (três) unidades novas")
    assert n == 3
    assert ev
