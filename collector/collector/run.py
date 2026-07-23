"""Ponto de entrada do coletor (M1 / M4).

Uso:
    # um perfil salvo (pelo nome exato em perfis_captacao)
    python -m collector.run --perfil "Locação de veículos 4x4"

    # todos os perfis ativos (é o que o cron diário roda)
    python -m collector.run --todos-perfis

    # filtro ad-hoc, sem precisar de perfil salvo
    python -m collector.run --filtro '{"termos":["locação de veículos"],"uf":["SC"]}'

Fluxo por perfil (doc 02 §"Fluxo de uma rodada diária"):
    busca(termos) -> filtra listagem -> enriquece -> [analisa PDF] -> upsert
    -> na 1ª vez que um contrato aparece, emite lead_eventos(novo_contrato).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import dedup, enrich
from .config import settings
from .db import Database
from .pncp_client import buscar_perfil


def _perfil_do_filtro(filtro: dict) -> dict:
    """Normaliza um filtro ad-hoc para o mesmo formato de um perfil salvo."""
    return {
        "id": None,
        "nome": filtro.get("nome", "ad-hoc"),
        "termos": filtro.get("termos") or [],
        "uf": filtro.get("uf") or [],
        "valor_min": filtro.get("valor_min"),
        "valor_max": filtro.get("valor_max"),
        "objeto_regex": filtro.get("objeto_regex"),
        "dias_janela": filtro.get("dias_janela", 30),
        "analisar_pdf": bool(filtro.get("analisar_pdf", False)),
    }


def coletar_perfil(db: Database, perfil: dict) -> dict:
    """Roda a coleta de um perfil e grava tudo. Retorna as métricas da rodada."""
    nome = perfil.get("nome", "?")
    termos = perfil.get("termos") or []
    analisar_pdf = bool(perfil.get("analisar_pdf"))
    if not termos:
        print(f"  ! perfil '{nome}' não tem termos — pulando")
        return {"perfil": nome, "vistos": 0, "novos": 0, "erros": 0}

    exec_id = db.iniciar_execucao(perfil.get("id"))
    print(f"\n[perfil] {nome} — {len(termos)} termos, analisar_pdf={analisar_pdf}")

    bruto = buscar_perfil(termos)
    candidatos = dedup.filtrar_listagem(dedup.dedupe_por_controle(bruto), perfil)
    print(f"  busca: {len(bruto)} brutos -> {len(candidatos)} após filtro do perfil")

    vistos = novos = erros = 0
    exemplos_novos: list[str] = []
    with ThreadPoolExecutor(max_workers=settings.workers) as ex:
        futs = {ex.submit(enrich.enriquecer, c, analisar_pdf): c for c in candidatos}
        for n, f in enumerate(as_completed(futs), 1):
            try:
                contrato = f.result()
                if not contrato:
                    continue
                res = db.upsert_contrato(contrato, perfil.get("id"))
                vistos += 1
                if res["novo"] and res["empresa_id"]:
                    novos += 1
                    desc = _descricao_evento(contrato)
                    db.registrar_evento_novo(res["empresa_id"], res["contrato_id"], desc)
                    if len(exemplos_novos) < 5:
                        exemplos_novos.append(contrato["numero_controle_pncp"])
            except Exception as e:
                erros += 1
                print(f"  ! erro: {e}")
            if n % 25 == 0:
                print(f"  ... {n}/{len(candidatos)}")

    db.finalizar_execucao(
        exec_id, vistos, novos, erros,
        {"termos": termos, "brutos": len(bruto), "candidatos": len(candidatos),
         "exemplos_novos": exemplos_novos},
    )
    print(f"  -> vistos={vistos} novos={novos} erros={erros}")
    return {"perfil": nome, "vistos": vistos, "novos": novos, "erros": erros}


def _descricao_evento(contrato: dict) -> str:
    emp = (contrato.get("empresa") or {}).get("razao_social") or "empresa"
    obj = (contrato.get("objeto") or "")[:80]
    val = contrato.get("valor_global")
    val_s = f" — R$ {val:,.2f}" if val else ""
    return f"Novo contrato de {emp}: {obj}{val_s}"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Coletor PNCP -> Supabase")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--perfil", help="nome de um perfil salvo em perfis_captacao")
    g.add_argument("--todos-perfis", action="store_true", help="roda todos os perfis ativos")
    g.add_argument("--filtro", help="JSON de filtro ad-hoc (sem perfil salvo)")
    p.add_argument("--notificar", action="store_true",
                   help="dispara o notificador ao final (M6, ainda não implementado)")
    args = p.parse_args(argv)

    t0 = time.time()
    db = Database()

    if args.filtro:
        perfil = _perfil_do_filtro(json.loads(args.filtro))
        perfis = [perfil]
    elif args.perfil:
        perfil = db.perfil_por_nome(args.perfil)
        if not perfil:
            print(f"Perfil '{args.perfil}' não encontrado em perfis_captacao.", file=sys.stderr)
            return 2
        perfis = [perfil]
    else:  # --todos-perfis
        perfis = db.perfis_ativos()
        if not perfis:
            print("Nenhum perfil ativo em perfis_captacao.", file=sys.stderr)
            return 2

    resultados = [coletar_perfil(db, perfil) for perfil in perfis]

    total_novos = sum(r["novos"] for r in resultados)
    print(f"\n{'='*60}\nColeta concluída em {time.time()-t0:.0f}s — "
          f"{total_novos} contratos novos em {len(resultados)} perfil(is).")

    if args.notificar:
        print("[notificar] M6 (digest e-mail + WhatsApp) ainda não implementado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
