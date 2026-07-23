"""Camada de gravação no Supabase — upsert idempotente (M1).

Substitui a saída em JSON/XLSX do ``reference-code`` por escrita estruturada.
Idempotência (CLAUDE.md §6.5): chave natural ``numero_controle_pncp`` em
contratos, CNPJ em órgãos/empresas. Rodar duas vezes no mesmo dia não duplica
contrato nem dispara evento repetido.

Regras de negócio implementadas aqui:
  * primeira vez que um contrato aparece  -> ``primeira_vez=true`` + ``lead_eventos``
  * empresa nova/atualizada               -> vira/atualiza ``leads``
  * ``valor_total_contratado`` e ``qtd_contratos`` recalculados por empresa
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

from .config import settings


def _serial(v: Any) -> Any:
    return v.isoformat() if isinstance(v, date) else v


class Database:
    def __init__(self, client: Any = None):
        # import preguiçoso: o CLI e as funções puras não precisam do supabase-py
        if client is None:
            settings.require_supabase()
            from supabase import create_client

            client = create_client(settings.supabase_url, settings.supabase_service_role)
        self.c = client

    # ------------------------------------------------------------------ órgãos
    def upsert_orgao(self, orgao: dict) -> Optional[str]:
        if not orgao.get("cnpj"):
            return None
        row = {k: v for k, v in orgao.items() if v is not None}
        res = self.c.table("orgaos").upsert(row, on_conflict="cnpj").execute()
        return res.data[0]["id"] if res.data else self._id("orgaos", "cnpj", orgao["cnpj"])

    # ---------------------------------------------------------------- empresas
    def upsert_empresa(self, empresa: dict) -> Optional[str]:
        if not empresa.get("cnpj"):
            return None
        row = {k: v for k, v in empresa.items() if v is not None}
        res = self.c.table("empresas").upsert(row, on_conflict="cnpj").execute()
        return res.data[0]["id"] if res.data else self._id("empresas", "cnpj", empresa["cnpj"])

    # ---------------------------------------------------------------- contratos
    def contrato_existente(self, nc: str) -> Optional[dict]:
        res = (
            self.c.table("contratos")
            .select("id, primeira_vez")
            .eq("numero_controle_pncp", nc)
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    def upsert_contrato(
        self, contrato: dict, perfil_id: Optional[str] = None
    ) -> dict:
        """Grava contrato + órgão + empresa + itens de forma idempotente.

        Retorna ``{"contrato_id", "empresa_id", "novo": bool}``. ``novo=True`` só
        na primeira vez que este ``numero_controle_pncp`` é visto — é o gatilho de
        ``lead_eventos`` (feito pelo chamador via :meth:`registrar_evento_novo`).
        """
        nc = contrato["numero_controle_pncp"]
        existente = self.contrato_existente(nc)
        novo = existente is None

        orgao_id = self.upsert_orgao(contrato.get("orgao") or {})
        empresa_id = self.upsert_empresa(contrato.get("empresa") or {})

        row = {
            "numero_controle_pncp": nc,
            "orgao_id": orgao_id,
            "empresa_id": empresa_id,
            "numero_contrato": contrato.get("numero_contrato"),
            "objeto": contrato.get("objeto"),
            "modalidade": contrato.get("modalidade"),
            "esfera": contrato.get("esfera"),
            "uf": contrato.get("uf"),
            "municipio": contrato.get("municipio"),
            "valor_global": contrato.get("valor_global"),
            "valor_parcela": contrato.get("valor_parcela"),
            "numero_parcelas": contrato.get("numero_parcelas"),
            "data_assinatura": _serial(contrato.get("data_assinatura")),
            "data_inicio_vigencia": _serial(contrato.get("data_inicio_vigencia")),
            "data_fim_vigencia": _serial(contrato.get("data_fim_vigencia")),
            "veiculos_apurados": contrato.get("veiculos_apurados"),
            "valor_unitario_mensal": contrato.get("valor_unitario_mensal"),
            "fonte_valor": contrato.get("fonte_valor"),
            "evidencia": contrato.get("evidencia"),
            "pdf_url": contrato.get("pdf_url") or contrato.get("pdf_principal"),
            "url_portal": contrato.get("url_portal"),
            "primeira_vez": novo,
            "raw": contrato.get("raw"),
        }
        row = {k: v for k, v in row.items() if v is not None}
        res = self.c.table("contratos").upsert(row, on_conflict="numero_controle_pncp").execute()
        contrato_id = res.data[0]["id"] if res.data else existente["id"]

        self._replace_itens(contrato_id, contrato.get("itens") or [])

        if empresa_id:
            self._sync_lead(empresa_id, perfil_id)

        return {"contrato_id": contrato_id, "empresa_id": empresa_id, "novo": novo}

    def _replace_itens(self, contrato_id: str, itens: list[dict]) -> None:
        """Substitui os itens do contrato (idempotente: apaga e reinsere)."""
        self.c.table("contrato_itens").delete().eq("contrato_id", contrato_id).execute()
        linhas = [
            {
                "contrato_id": contrato_id,
                "numero_item": it.get("numero_item"),
                "descricao": it.get("descricao"),
                "unidade": it.get("unidade"),
                "quantidade": it.get("quantidade"),
                "valor_unitario": it.get("valor_unitario"),
                "valor_total": it.get("valor_total"),
            }
            for it in itens
        ]
        if linhas:
            self.c.table("contrato_itens").insert(linhas).execute()

    # -------------------------------------------------------------------- leads
    def _sync_lead(self, empresa_id: str, perfil_id: Optional[str]) -> str:
        """Garante um lead por empresa e recalcula totais a partir dos contratos."""
        contratos = (
            self.c.table("contratos")
            .select("valor_global")
            .eq("empresa_id", empresa_id)
            .execute()
        ).data or []
        total = sum(float(c.get("valor_global") or 0) for c in contratos)
        qtd = len(contratos)

        lead = (
            self.c.table("leads").select("id").eq("empresa_id", empresa_id).limit(1).execute()
        ).data
        if lead:
            lead_id = lead[0]["id"]
            self.c.table("leads").update(
                {"valor_total_contratado": total, "qtd_contratos": qtd}
            ).eq("id", lead_id).execute()
        else:
            row = {"empresa_id": empresa_id, "valor_total_contratado": total, "qtd_contratos": qtd}
            if perfil_id:
                row["perfil_id"] = perfil_id
            res = self.c.table("leads").insert(row).execute()
            lead_id = res.data[0]["id"]
        return lead_id

    def registrar_evento_novo(
        self, empresa_id: str, contrato_id: str, descricao: str, tipo: str = "novo_contrato"
    ) -> None:
        """Emite um ``lead_evento`` (só na primeira vez que o contrato aparece)."""
        lead = (
            self.c.table("leads").select("id").eq("empresa_id", empresa_id).limit(1).execute()
        ).data
        if not lead:
            return
        self.c.table("lead_eventos").insert(
            {"lead_id": lead[0]["id"], "contrato_id": contrato_id, "tipo": tipo, "descricao": descricao}
        ).execute()

    # ----------------------------------------------------------- observabilidade
    def iniciar_execucao(self, perfil_id: Optional[str]) -> str:
        row = {"perfil_id": perfil_id} if perfil_id else {}
        res = self.c.table("coleta_execucoes").insert(row).execute()
        return res.data[0]["id"]

    def finalizar_execucao(self, exec_id: str, vistos: int, novos: int, erros: int, detalhe: dict) -> None:
        from datetime import datetime, timezone

        self.c.table("coleta_execucoes").update(
            {
                "terminado_em": datetime.now(timezone.utc).isoformat(),
                "contratos_vistos": vistos,
                "contratos_novos": novos,
                "erros": erros,
                "detalhe": detalhe,
            }
        ).eq("id", exec_id).execute()

    # ------------------------------------------------------------------- perfis
    def perfis_ativos(self) -> list[dict]:
        return (self.c.table("perfis_captacao").select("*").eq("ativo", True).execute()).data or []

    def perfil_por_nome(self, nome: str) -> Optional[dict]:
        res = self.c.table("perfis_captacao").select("*").eq("nome", nome).limit(1).execute()
        return res.data[0] if res.data else None

    # -------------------------------------------------------------------- util
    def _id(self, tabela: str, coluna: str, valor: str) -> Optional[str]:
        res = self.c.table(tabela).select("id").eq(coluna, valor).limit(1).execute()
        return res.data[0]["id"] if res.data else None
