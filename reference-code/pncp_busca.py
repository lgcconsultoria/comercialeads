#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PNCP 4x4 Hunter — busca otimizada de contratos VIGENTES de locação de
camionete/veículo 4x4 com valor unitário acima de um piso configurável.

Arquitetura (3 estágios, todos paralelos):
  1. SEARCH   -> /api/search/  (multi-termo, paginado, dedupe por numero_controle_pncp)
  2. ENRICH   -> /api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{seq}          (detalhe)
                 /api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens      (valor unitário)
                 /api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{seq}/arquivos (PDF)
  3. FILTER   -> regex de relevância + piso de valor unitário + vigência

Cache em disco (.cache/) para não repetir chamadas entre execuções.
"""

import os, re, json, time, hashlib, unicodedata
import urllib.request, urllib.parse, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime

# ----------------------------------------------------------------------------
# CONFIGURAÇÃO
# ----------------------------------------------------------------------------
PISO_UNITARIO = 14300.00          # R$ — valor unitário mínimo do item
HOJE          = date.today()
WORKERS       = 12
CACHE_DIR     = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache")
OUT_JSON      = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contratos_4x4.json")

BASE_SEARCH   = "https://pncp.gov.br/api/search/"
BASE_API      = "https://pncp.gov.br/api/pncp/v1"
BASE_PORTAL   = "https://pncp.gov.br/app/contratos"

# Termos de busca — cobrem as várias formas como os órgãos escrevem o objeto
TERMOS = [
    "locação 4x4",
    "locação de veículos 4x4",
    "camionete 4x4",
    "caminhonete 4x4",
    "pick-up 4x4",
    "pickup 4x4",
    "locação de veículos sem motorista",
    "locação de veículo sem condutor",
    "veículo utilitário 4x4",
    "locação camionete cabine dupla",
    "locação de caminhonete cabine dupla 4x4",
    "tração 4x4 locação",
]

# --- Camada A: carroceria compatível com camionete/pick-up/SUV ---
RE_CARROCERIA = re.compile(
    r"\b(camion[ei]te|caminhonete|pick[\s\-]?up|picape|suv|"
    r"cabine\s+dupla|cabine\s+simples)\b", re.I)
# --- Camada B: tração 4x4 explícita ---
RE_4X4 = re.compile(r"(\b4\s?x\s?4\b|\b4wd\b|\bawd\b|"
                    r"tra[cç][aã]o\s+(4\s?x\s?4|integral|nas\s+quatro))", re.I)
# --- Camada C: é locação ---
RE_LOCACAO = re.compile(
    r"\b(loca[cç][aã]o|locar|aluguel|alugar|arrendamento|"
    r"presta[cç][aã]o\s+de\s+servi[cç]os?\s+de\s+(transporte|loca))", re.I)
# --- Camada D: descarte duro (máquinas, ônibus, vans, motos) ---
RE_EXCLUI = re.compile(
    r"\b(retroescavadeira|p[aá]\s+carregadeira|motoniveladora|trator|"
    r"colheitadeira|rolo\s+compactador|escavadeira|empilhadeira|"
    r"moto\s?niveladora|patrol|caminh[aã]o|[oô]nibus|micro[\s\-]?[oô]nibus|"
    r"\bvan\b|furg[aã]o|\bbau\b|\bbaú\b|ambul[aâ]ncia|motocicleta|"
    r"\bmoto\b|quadriciclo|carreta|guincho|betoneira|\bhatch\b|\bsedan\b)", re.I)
# Unidade que indica preço por período (mensal/diária)
RE_UNID_MENSAL = re.compile(r"m[eê]s|mensal|servi[cç]o|unidade", re.I)

# Quantidade de veículos: TODAS as ocorrências "NN (extenso) <substantivo-veículo>".
# Precisa somar, não pegar a primeira: "locação de 01 veículo passeio + 01 picape" = 2.
RE_QTD_DESC = re.compile(
    r"\b(\d{1,3})\s*(?:\([^)]{2,20}\)\s*)?"
    r"(ve[ií]culos?|camion[ei]tes?|caminhonetes?|pick[\s\-]?ups?|picapes?|"
    r"autom[oó]ve[il]s?|utilit[aá]rios?|suvs?)\b", re.I)
NUM_EXTENSO = {"um":1,"uma":1,"dois":2,"duas":2,"tres":3,"quatro":4,"cinco":5,
               "seis":6,"sete":7,"oito":8,"nove":9,"dez":10,"onze":11,"doze":12}


# ----------------------------------------------------------------------------
# INFRA: HTTP com cache, retry e backoff
# ----------------------------------------------------------------------------
os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_path(url: str) -> str:
    return os.path.join(CACHE_DIR, hashlib.sha1(url.encode()).hexdigest() + ".json")


def get_json(url: str, tentativas: int = 3, use_cache: bool = True):
    """GET com cache em disco. Retorna None em 204/404/erro definitivo."""
    cp = _cache_path(url)
    if use_cache and os.path.exists(cp):
        try:
            with open(cp) as f:
                return json.load(f)
        except Exception:
            pass

    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={
                "Accept": "application/json",
                "User-Agent": "Mozilla/5.0 (compatible; PNCP-Pesquisa/1.0)",
            })
            with urllib.request.urlopen(req, timeout=45) as r:
                if r.status == 204:
                    data = []
                else:
                    raw = r.read().decode("utf-8", errors="replace")
                    data = json.loads(raw) if raw.strip() else []
            with open(cp, "w") as f:
                json.dump(data, f)
            return data
        except urllib.error.HTTPError as e:
            if e.code in (404, 204, 400):
                with open(cp, "w") as f:
                    json.dump(None, f)
                return None
            time.sleep(1.5 * (i + 1))
        except Exception:
            time.sleep(1.5 * (i + 1))
    return None


def norm(s):
    if not s:
        return ""
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()


# ----------------------------------------------------------------------------
# ESTÁGIO 1 — BUSCA
# ----------------------------------------------------------------------------
def buscar_termo(termo: str, max_paginas: int = 25):
    """Pagina a busca do PNCP para um termo. Retorna lista de itens crus."""
    achados, pagina = [], 1
    while pagina <= max_paginas:
        qs = urllib.parse.urlencode({
            "q": termo,
            "tipos_documento": "contrato",
            "status": "vigente",
            "ordenacao": "-data",
            "pagina": pagina,
            "tam_pagina": 50,
        })
        data = get_json(f"{BASE_SEARCH}?{qs}")
        if not data or not data.get("items"):
            break
        achados.extend(data["items"])
        total = data.get("total", 0)
        if pagina * 50 >= total:
            break
        pagina += 1
    return achados


def estagio_busca():
    bruto = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(buscar_termo, t): t for t in TERMOS}
        for f in as_completed(futs):
            termo = futs[f]
            try:
                items = f.result()
            except Exception as e:
                print(f"  ! erro em '{termo}': {e}")
                continue
            novos = 0
            for it in items:
                k = it.get("numero_controle_pncp")
                if k and k not in bruto:
                    bruto[k] = it
                    novos += 1
            print(f"  '{termo}': {len(items)} resultados ({novos} novos)")
    return list(bruto.values())


# ----------------------------------------------------------------------------
# FILTRO DE RELEVÂNCIA E VIGÊNCIA
# ----------------------------------------------------------------------------
def relevante(desc: str, estrito: bool = False) -> bool:
    """estrito=True exige 4x4 explícito (usado no nível do ITEM).
    estrito=False aceita carroceria compatível (usado na triagem do contrato)."""
    d = norm(desc)
    if RE_EXCLUI.search(d):
        return False
    if not RE_LOCACAO.search(d):
        return False
    if estrito:
        return bool(RE_4X4.search(d) and RE_CARROCERIA.search(d))
    return bool(RE_4X4.search(d) or RE_CARROCERIA.search(d))


def qtd_veiculos_na_descricao(desc: str):
    """SOMA todas as quantidades de veículos citadas na descrição.
    'locação de 01 veículo passeio e 01 picape cabine simples' -> 2
    'LOCAÇÃO DE 06 (SEIS) VEÍCULOS' -> 6
    Retorna None se não achar nada."""
    d = norm(desc)
    total, achados = 0, 0
    for m in RE_QTD_DESC.finditer(d):
        try:
            n = int(m.group(1))
        except Exception:
            continue
        # descarta números que claramente não são contagem de veículos
        if not (1 <= n <= 200):
            continue
        total += n
        achados += 1
    if achados:
        return min(total, 200)
    # fallback: número por extenso ("(um) veículo")
    for palavra, n in NUM_EXTENSO.items():
        if re.search(rf"\(\s*{palavra}\s*\)\s*(ve[ií]culos?|camion|caminhon|pick|picape)",
                     d, re.I):
            return n
    return None


def vigente(item) -> bool:
    if item.get("cancelado"):
        return False
    fim = item.get("data_fim_vigencia")
    if not fim:
        return True
    try:
        return datetime.strptime(fim[:10], "%Y-%m-%d").date() >= HOJE
    except Exception:
        return True


# ----------------------------------------------------------------------------
# ESTÁGIO 2 — ENRIQUECIMENTO
# ----------------------------------------------------------------------------
def parse_controle(nc: str):
    """'11497013000134-1-000024/2025' -> (cnpj, seq, ano)"""
    try:
        esq, ano = nc.split("/")
        cnpj, _tipo, seq = esq.split("-")
        return cnpj, int(seq), int(ano)
    except Exception:
        return None, None, None


def melhores_itens(cnpj, seq, ano):
    """Itens 4x4 da compra vinculada, com valor unitário homologado e
    normalização para R$/veículo/mês."""
    itens = get_json(f"{BASE_API}/orgaos/{cnpj}/compras/{ano}/{seq}/itens") or []
    saida = []
    for it in itens:
        desc = it.get("descricao") or ""
        if not relevante(desc, estrito=True):     # <- exige 4x4 explícito no item
            continue
        vu = it.get("valorUnitarioEstimado")
        homologado = None
        res = get_json(
            f"{BASE_API}/orgaos/{cnpj}/compras/{ano}/{seq}/itens/"
            f"{it.get('numeroItem')}/resultados") or []
        if isinstance(res, list) and res:
            hom = [r for r in res if r.get("valorUnitarioHomologado")]
            if hom:
                homologado = max(float(r["valorUnitarioHomologado"]) for r in hom)

        vu_final = homologado if homologado else (float(vu) if vu else None)
        unid = it.get("unidadeMedida") or ""
        n_veic = qtd_veiculos_na_descricao(desc)

        # --- normalização para R$/veículo/mês ---
        por_veiculo, confianca = None, None
        if vu_final:
            if not RE_UNID_MENSAL.search(norm(unid)):
                # unidade não é período (ex.: KM, LOTE) -> não normalizável
                confianca = "NAO_NORMALIZAVEL"
            elif n_veic and n_veic > 1:
                por_veiculo = vu_final / n_veic
                confianca = f"MEDIA (÷{n_veic} veíc. da descrição)"
            else:
                por_veiculo = vu_final
                confianca = "ALTA (item = 1 veículo/mês)"
            # sanity check: camionete 4x4 acima de R$60k/mês é quase certo lote
            if por_veiculo and por_veiculo > 60000:
                confianca = "BAIXA (provável lote/total — conferir PDF)"

        saida.append({
            "numero_item": it.get("numeroItem"),
            "descricao": desc,
            "unidade": unid,
            "quantidade": it.get("quantidade"),
            "veiculos_na_descricao": n_veic,
            "valor_unitario_estimado": float(vu) if vu else None,
            "valor_unitario_homologado": homologado,
            "valor_unitario": vu_final,
            "valor_mensal_por_veiculo": round(por_veiculo, 2) if por_veiculo else None,
            "confianca": confianca,
            "situacao": it.get("situacaoCompraItemNome"),
        })
    return saida


def enriquecer(item):
    nc = item["numero_controle_pncp"]
    cnpj, seq, ano = parse_controle(nc)
    if not cnpj:
        return None

    det = get_json(f"{BASE_API}/orgaos/{cnpj}/contratos/{ano}/{seq}") or {}
    arqs = get_json(f"{BASE_API}/orgaos/{cnpj}/contratos/{ano}/{seq}/arquivos") or []
    pdfs = [{"titulo": a.get("titulo"), "tipo": a.get("tipoDocumentoNome"), "url": a.get("url")}
            for a in arqs if isinstance(a, dict)]

    itens = []
    nc_compra = det.get("numeroControlePncpCompra")
    if nc_compra:
        c2, s2, a2 = parse_controle(nc_compra)
        if c2:
            itens = melhores_itens(c2, s2, a2)

    # melhor item = maior R$/veículo/mês normalizado
    normalizados = [i for i in itens if i["valor_mensal_por_veiculo"]]
    melhor = max(normalizados, key=lambda i: i["valor_mensal_por_veiculo"]) if normalizados else None
    vus = [i["valor_unitario"] for i in itens if i["valor_unitario"]]
    vu_max = max(vus) if vus else None

    # ---- CASCATA DE ESTIMATIVA (o que vale é o CONTRATO, não a ata) ----
    parcela = det.get("valorParcela")
    nparc = det.get("numeroParcelas") or 0
    glob = det.get("valorGlobal") or item.get("valor_global")

    # meses de vigência — NÃO confiar em numeroParcelas (muitos órgãos põem 1)
    meses_vig = None
    try:
        ini = datetime.strptime(item["data_inicio_vigencia"][:10], "%Y-%m-%d").date()
        fim = datetime.strptime(item["data_fim_vigencia"][:10], "%Y-%m-%d").date()
        meses_vig = max(1, round((fim - ini).days / 30.44))
    except Exception:
        pass

    # 1) mensal do contrato.
    #    DECLARADO = o PNCP publica a mensalização (numeroParcelas > 1).
    #    INFERIDO  = numeroParcelas=1; o valor global é teto do período inteiro e a
    #                divisão por meses é premissa nossa, não dado oficial.
    # valorParcela só vale se for COERENTE: parcela × nº de parcelas ≈ global.
    # Sem esse teste, órgãos que lançam parcela = valor total (Itaporanga/PB:
    # parcela 54.000, 2 parcelas, global 54.000) fazem o mensal estourar 12x.
    parcela_coerente = bool(
        parcela and nparc and nparc > 1 and glob and
        abs(float(parcela) * nparc - float(glob)) <= max(1.0, float(glob) * 0.02))
    if parcela_coerente:
        mensal_contrato = float(parcela)
        base_mensal, mensal_declarado = f"valorParcela declarado ({nparc}x)", True
    elif parcela and nparc and nparc > 1 and glob:
        # dado incoerente: cai para a inferência e registra o motivo
        mensal_contrato = float(glob) / meses_vig if meses_vig else None
        base_mensal, mensal_declarado = (
            f"INFERIDO: global ÷ {meses_vig} meses (valorParcela {float(parcela):,.2f} × "
            f"{nparc} = {float(parcela)*nparc:,.2f} ≠ global {float(glob):,.2f}, "
            f"dado incoerente e descartado)", False)
    elif glob and meses_vig:
        mensal_contrato = float(glob) / meses_vig
        base_mensal, mensal_declarado = (
            f"INFERIDO: valor global ÷ {meses_vig} meses (PNCP não declara parcelas)", False)
    else:
        mensal_contrato, base_mensal, mensal_declarado = None, None, False
    # 2) quantos veículos. Item e objeto podem discordar (TJ/AC: o item fala de
    #    3 veículos de uma comarca, o objeto declara os 24 do contrato inteiro).
    #    Adota-se o MAIOR: errar para mais baixa o R$/veículo e evita afirmar
    #    que um contrato passa do piso quando não passa.
    n_item = melhor["veiculos_na_descricao"] if melhor else None
    n_obj = qtd_veiculos_na_descricao(item.get("description", ""))
    n_veic = max([x for x in (n_item, n_obj) if x], default=None)
    # 3) R$/veículo/mês + tier de confiança
    #    TETO_1_VEIC: acima disso, um "por veículo" só pode ser frota mal declarada
    TETO_1_VEIC = 60000.0     # camionete 4x4 acima disso/mês = frota mal declarada
    if mensal_contrato and n_veic:
        por_veic = mensal_contrato / n_veic
        conf, tier = f"{base_mensal} ÷ {n_veic} veíc. declarados", 1
    elif melhor and melhor["veiculos_na_descricao"]:
        por_veic = melhor["valor_mensal_por_veiculo"]
        conf, tier = f"item da ata ÷ {melhor['veiculos_na_descricao']} veíc. declarados", 2
    elif mensal_contrato:
        por_veic = mensal_contrato
        conf, tier = f"{base_mensal}; nº de veículos NÃO declarado (pode ser frota)", 2
    elif melhor:
        por_veic = melhor["valor_mensal_por_veiculo"]
        conf, tier = "só preço de ata/registro (pode ser lote)", 3
    else:
        por_veic, conf, tier = None, "SEM DADOS", 3

    # --- rebaixamentos (cada um derruba a confiança em 1 nível) ---
    # (a) mensalização inferida por nós, não declarada pelo PNCP
    if tier == 1 and not mensal_declarado:
        tier = 2
    # (b) sem item 4x4 confirmado na licitação
    if tier == 1 and not melhor:
        conf, tier = conf + "; sem item 4x4 na licitação", 2
    # (c) trava de sanidade: nenhum veículo isolado custa > TETO -> é frota
    if por_veic and por_veic > TETO_1_VEIC:
        conf = f"R$ {por_veic:,.0f}/mês é frota, não 1 veículo — conferir PDF"
        tier = 3
    conf = {1: "ALTA — ", 2: "MEDIA — ", 3: "BAIXA — "}[tier] + conf

    return {
        "numero_controle_pncp": nc,
        "contrato": item.get("title"),
        "objeto": item.get("description"),
        "orgao": item.get("orgao_nome"),
        "cnpj_orgao": cnpj,
        "uf": item.get("uf"),
        "municipio": item.get("municipio_nome"),
        "esfera": item.get("esfera_nome"),
        "fornecedor": det.get("nomeRazaoSocialFornecedor"),
        "cnpj_fornecedor": det.get("niFornecedor"),
        "modalidade": item.get("modalidade_licitacao_nome"),
        "data_assinatura": item.get("data_assinatura"),
        "vigencia_inicio": item.get("data_inicio_vigencia"),
        "vigencia_fim": item.get("data_fim_vigencia"),
        "valor_global": item.get("valor_global"),
        "valor_parcela": float(parcela) if parcela else None,
        "numero_parcelas": det.get("numeroParcelas"),
        "mensal_contrato": round(mensal_contrato, 2) if mensal_contrato else None,
        "base_calculo_mensal": base_mensal,
        "mensal_declarado_pelo_pncp": mensal_declarado,
        "meses_vigencia": meses_vig,
        "veiculos_estimados": n_veic,
        "mensal_por_veiculo": round(por_veic, 2) if por_veic else None,
        "confianca": conf,
        "tier": tier,
        "tem_4x4_explicito": bool(RE_4X4.search(norm(item.get("description", "")))
                                  or (melhor and RE_4X4.search(norm(melhor["descricao"])))),
        "vu_item_ata": vu_max,          # referência da ata/licitação (pode ser lote)
        "item_referencia": melhor["descricao"][:300] if melhor else None,
        "unidade_item": melhor["unidade"] if melhor else None,
        "itens": itens,
        "url_portal": f"{BASE_PORTAL}/{cnpj}/{ano}/{seq}",
        "pdfs": pdfs,
        "pdf_principal": pdfs[0]["url"] if pdfs else None,
    }


# ----------------------------------------------------------------------------
# MAIN
# ----------------------------------------------------------------------------
def main():
    t0 = time.time()
    print("=" * 70)
    print(f"PNCP 4x4 HUNTER — piso de valor unitário: R$ {PISO_UNITARIO:,.2f}")
    print(f"Vigentes em {HOJE.strftime('%d/%m/%Y')} | {len(TERMOS)} termos de busca")
    print("=" * 70)

    print("\n[1/3] Buscando...")
    bruto = estagio_busca()
    print(f"  -> {len(bruto)} contratos únicos encontrados")

    candidatos = [i for i in bruto if relevante(i.get("description", "")) and vigente(i)]
    print(f"  -> {len(candidatos)} passaram no filtro de relevância + vigência")

    print(f"\n[2/3] Enriquecendo {len(candidatos)} contratos (itens, valores, PDFs)...")
    enriquecidos = []
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(enriquecer, c) for c in candidatos]
        for n, f in enumerate(as_completed(futs), 1):
            try:
                r = f.result()
                if r:
                    enriquecidos.append(r)
            except Exception as e:
                print(f"  ! {e}")
            if n % 25 == 0:
                print(f"  ... {n}/{len(candidatos)}")

    print("\n[3/3] Aplicando piso de R$/veículo/mês...")
    aprovados, sem_item = [], []
    for c in enriquecidos:
        v = c["mensal_por_veiculo"]
        if v and v > PISO_UNITARIO and c["tier"] in (1, 2):
            aprovados.append(c)          # passou no piso com base defensável
        else:
            sem_item.append(c)           # frota/indeterminado — revisar via PDF

    # dedupe: mesmo órgão + mesmo item + mesmo valor = contratos irmãos da mesma ata
    for c in aprovados:
        c["_chave_irmao"] = f"{c['cnpj_orgao']}|{c['mensal_por_veiculo']}|{(c['item_referencia'] or '')[:60]}"
    grupos = {}
    for c in aprovados:
        grupos.setdefault(c["_chave_irmao"], []).append(c)
    for g in grupos.values():
        for c in g:
            c["contratos_irmaos"] = len(g)

    aprovados.sort(key=lambda x: (x["tier"], -x["mensal_por_veiculo"]))
    sem_item.sort(key=lambda x: x.get("mensal_contrato") or 0, reverse=True)

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"gerado_em": datetime.now().isoformat(),
                   "piso_unitario": PISO_UNITARIO,
                   "total_bruto": len(bruto),
                   "candidatos": len(candidatos),
                   "aprovados": aprovados,
                   "sem_itens_publicados": sem_item},
                  f, ensure_ascii=False, indent=2)

    alta = sum(1 for c in aprovados if c["tier"] == 1)
    print(f"\n{'='*70}")
    print(f"APROVADOS (R$/veíc/mês > {PISO_UNITARIO:,.2f}): {len(aprovados)}  "
          f"[confiança ALTA: {alta}]")
    print(f"SEM ITENS PUBLICADOS (revisar via PDF): {len(sem_item)}")
    print(f"Tempo: {time.time()-t0:.1f}s | JSON: {OUT_JSON}")
    print("=" * 70)


if __name__ == "__main__":
    main()
