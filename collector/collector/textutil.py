"""Utilitários de texto e número compartilhados (norm / moeda BR).

Extraídos de ``reference-code`` para serem reusados por ``pncp_client``,
``enrich`` e ``pdf_reader`` sem duplicação.
"""
from __future__ import annotations

import unicodedata
from typing import Optional


def norm(s) -> str:
    """Remove acentos e normaliza para ASCII (para regex e full-text)."""
    if not s:
        return ""
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()


def moeda_br(txt: Optional[str]) -> Optional[float]:
    """'1.234,56' -> 1234.56 (ponto = milhar, vírgula = decimal)."""
    if txt is None:
        return None
    try:
        return float(str(txt).replace(".", "").replace(",", "."))
    except (ValueError, AttributeError):
        return None


def num(txt: Optional[str]) -> Optional[float]:
    """'7.200' -> 7200.0 (ponto é separador de milhar no Brasil)."""
    return moeda_br(txt)
