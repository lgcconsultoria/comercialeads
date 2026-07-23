"""Coletor PNCP → Supabase (M1).

Porta o motor validado de ``reference-code/`` para um pacote genérico,
parametrizado por *perfis de captação*, que grava contratos de forma
idempotente no Supabase.

Estágios:
    1. busca      (pncp_client)  — multi-termo + paginação + dedup
    2. enriquece  (enrich)       — contrato → fornecedor → compra → itens → PDF
    3. analisa    (pdf_reader)   — OCR + prova aritmética do valor unitário
    4. grava      (db)           — upsert por numero_controle_pncp / CNPJ
"""

__all__ = ["config", "http", "pncp_client", "enrich", "pdf_reader", "db", "dedup"]
