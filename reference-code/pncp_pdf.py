#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ESTÁGIO 4 — LEITURA DOS PDFs.

A API do PNCP não declara quantos veículos o contrato tem, e por isso o valor
"por veículo/mês" fica indeterminado na maioria dos casos. O PDF do contrato
declara. Este módulo baixa o PDF, extrai o texto (com OCR quando é digitalizado)
e resgata três coisas que a API não dá:

  1. Quantos veículos           -> "sendo 03 (três) unidades"
  2. Qual a unidade de preço    -> MÊS / HORA / DIÁRIA / KM
  3. Valor unitário explícito   -> "R$ 96,00" na coluna PREÇO UNIT.

Cada achado vem com o TRECHO do PDF que o sustenta, para auditoria.

Uso: python3 pncp_pdf.py            (processa todos os candidatos)
     python3 pncp_pdf.py --limite 20
"""
import os, re, io, json, sys, time, subprocess, unicodedata, tempfile, shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

AQUI     = os.path.dirname(os.path.abspath(__file__))
# cache pesado (PDFs e textos) fora da pasta de entrega — mude com PNCP_CACHE
CACHE    = os.environ.get("PNCP_CACHE", os.path.join(tempfile.gettempdir(), "pncp_cache"))
PDF_DIR  = os.path.join(CACHE, "pdfs")
TXT_DIR  = os.path.join(CACHE, "pdftxt")
IN_JSON  = os.path.join(AQUI, "contratos_4x4.json")
OUT_JSON = os.path.join(AQUI, "contratos_4x4_pdf.json")
WORKERS  = 8
os.makedirs(PDF_DIR, exist_ok=True)
os.makedirs(TXT_DIR, exist_ok=True)

NUM_EXTENSO = {"um":1,"uma":1,"dois":2,"duas":2,"tres":3,"quatro":4,"cinco":5,
               "seis":6,"sete":7,"oito":8,"nove":9,"dez":10,"onze":11,"doze":12,
               "treze":13,"quatorze":14,"catorze":14,"quinze":15,"dezesseis":16,
               "dezessete":17,"dezoito":18,"dezenove":19,"vinte":20}

# ---------------------------------------------------------------- utilidades
def norm(s):
    if not s:
        return ""
    return unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()


def moeda_br(txt):
    """'1.234,56' -> 1234.56"""
    try:
        return float(txt.replace(".", "").replace(",", "."))
    except Exception:
        return None


# ---------------------------------------------------------- download + texto
def baixar(c):
    url = c.get("pdf_principal")
    if not url:
        return None
    fn = os.path.join(PDF_DIR, c["numero_controle_pncp"].replace("/", "-") + ".pdf")
    if os.path.exists(fn) and os.path.getsize(fn) > 1000:
        return fn
    for tent in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                dados = r.read()
            if len(dados) < 1000:
                return None
            with open(fn, "wb") as f:
                f.write(dados)
            return fn
        except Exception:
            time.sleep(1.5 * (tent + 1))
    return None


def detectar_formato(caminho):
    """O PNCP serve o anexo do contrato em PDF, RTF, DOC, DOCX ou ZIP — e a
    extensão mente. Detecta pelos magic bytes."""
    with open(caminho, "rb") as f:
        cab = f.read(8)
    if cab.startswith(b"%PDF"):
        return "pdf"
    if cab.startswith(b"{\\rtf"):
        return "rtf"
    if cab.startswith(b"PK\x03\x04"):
        return "zip"          # docx/xlsx/zip — resolvido abaixo
    if cab.startswith(b"\xd0\xcf\x11\xe0"):
        return "doc"          # OLE2 (doc/xls antigos)
    return "desconhecido"


def _ocr_pdf(pdf, paginas, dpi=150):
    """OCR de PDF digitalizado. Dir temporário exclusivo: sem isso as threads
    apagam as imagens umas das outras e o OCR volta vazio.
    150 dpi: medido, entrega o mesmo texto que 300 dpi em ~25% menos tempo.
    OMP_THREAD_LIMIT=1: sem isso cada tesseract abre N threads e os workers
    brigam pelas mesmas CPUs, derrubando a vazão."""
    tmp = tempfile.mkdtemp(prefix="ocr_")
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    try:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-f", "1",
                        "-l", str(paginas), pdf, os.path.join(tmp, "pg")],
                       capture_output=True, timeout=240)
        partes = []
        for img in sorted(os.listdir(tmp)):
            r = subprocess.run(
                ["tesseract", os.path.join(tmp, img), "-", "-l", "eng",
                 "--psm", "6", "-c", "preserve_interword_spaces=1"],
                capture_output=True, timeout=180, env=env)
            partes.append(r.stdout.decode("utf-8", errors="replace"))
        return "\n".join(partes)
    except Exception:
        return ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _via_libreoffice(caminho):
    """Converte doc/docx/rtf para txt via LibreOffice headless."""
    tmp = tempfile.mkdtemp(prefix="lo_")
    try:
        subprocess.run(["soffice", "--headless", "--norestore",
                        f"-env:UserInstallation=file://{tmp}/prof",
                        "--convert-to", "txt:Text", "--outdir", tmp, caminho],
                       capture_output=True, timeout=180)
        for f in os.listdir(tmp):
            if f.endswith(".txt"):
                return open(os.path.join(tmp, f), encoding="utf-8",
                            errors="replace").read()
    except Exception:
        pass
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ""


def paginas_pdf(caminho):
    try:
        r = subprocess.run(["pdfinfo", caminho], capture_output=True, timeout=30)
        m = re.search(r"Pages:\s+(\d+)", r.stdout.decode("utf-8", errors="replace"))
        return int(m.group(1)) if m else None
    except Exception:
        return None


def extrair_texto(caminho, ocr_paginas=14):
    """Extrai texto de qualquer formato que o PNCP entregue.
    Retorna (texto, metodo).

    ocr_paginas=14 por um motivo concreto: a tabela de itens — que traz o QTD
    de veículos e o preço unitário — costuma estar na página 3-6, depois das
    cláusulas. OCR de 2 páginas fazia o pipeline concluir 'nº de veículos não
    declarado' quando o contrato declarava, sim, na página 4."""
    txt_fn = os.path.join(TXT_DIR, os.path.basename(caminho) + ".txt")
    if os.path.exists(txt_fn):
        return open(txt_fn, encoding="utf-8", errors="replace").read(), "cache"

    fmt = detectar_formato(caminho)
    texto, metodo = "", fmt

    if fmt == "pdf":
        try:
            texto = subprocess.run(["pdftotext", "-layout", caminho, "-"],
                                   capture_output=True, timeout=90
                                   ).stdout.decode("utf-8", errors="replace")
        except Exception:
            texto = ""
        # cobertura: um contrato tem ~2.000+ chars por página. Bem abaixo disso
        # significa camada de texto parcial (capa digital + miolo escaneado) e
        # o OCR precisa entrar mesmo havendo "algum" texto.
        npag = paginas_pdf(caminho) or 1
        if len(texto.strip()) < max(400, 900 * npag):
            metodo = "pdf+ocr"
            ocr = _ocr_pdf(caminho, min(ocr_paginas, npag))
            if len(ocr.strip()) > len(texto.strip()):
                texto = ocr

    elif fmt == "rtf":
        try:
            from striprtf.striprtf import rtf_to_text
            bruto = open(caminho, encoding="latin-1", errors="replace").read()
            texto = rtf_to_text(bruto, errors="ignore")
        except Exception:
            texto = ""
        if len(texto.strip()) < 200:
            metodo = "rtf+libreoffice"
            texto = _via_libreoffice(caminho)

    elif fmt == "zip":
        # docx é um zip; tenta docx, senão procura PDF dentro
        try:
            import docx
            texto = "\n".join(p.text for p in docx.Document(caminho).paragraphs)
            # tabelas do docx: onde costuma estar o preço unitário
            for t in docx.Document(caminho).tables:
                for linha in t.rows:
                    texto += "\n" + "  ".join(cel.text for cel in linha.cells)
            metodo = "docx"
        except Exception:
            texto = ""
        if len(texto.strip()) < 200:
            metodo = "zip"
            tmp = tempfile.mkdtemp(prefix="zip_")
            try:
                import zipfile
                with zipfile.ZipFile(caminho) as z:
                    z.extractall(tmp)
                for raiz, _, arqs in os.walk(tmp):
                    for a in arqs:
                        if a.lower().endswith(".pdf"):
                            sub, _ = extrair_texto(os.path.join(raiz, a), ocr_paginas)
                            texto += "\n" + sub
                            metodo = "zip>pdf"
            except Exception:
                pass
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

    elif fmt == "doc":
        metodo = "doc+libreoffice"
        texto = _via_libreoffice(caminho)

    with open(txt_fn, "w", encoding="utf-8") as f:
        f.write(texto or "")
    return texto or "", metodo


# ------------------------------------------------------------- parsers do PDF
# "sendo 03 (três) unidades" / "03 (três) caminhonetes" / "quantidade: 03"
RE_SENDO = re.compile(
    r"sendo\s+(\d{1,3})\s*\(([a-zç~ãéê ]{2,20})\)\s*"
    r"(unidades?|ve[ií]culos?|camion[ei]tes?|caminhonetes?|pick[\s\-]?ups?|picapes?)",
    re.I)
RE_QTD_VEIC = re.compile(
    r"\b(\d{1,3})\s*\(\s*([a-zç~ãéê ]{2,20})\s*\)\s*"
    r"(ve[ií]culos?|camion[ei]tes?|caminhonetes?|pick[\s\-]?ups?|picapes?|unidades?)\b",
    re.I)
# número só por extenso: "LOCAÇÃO DE UM VEICULO TIPO CAMIONETE"
RE_EXTENSO_PURO = re.compile(
    r"(?:loca[cç][aã]o|contrata[cç][aã]o|aluguel)\s+(?:de\s+)?"
    r"(um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez)\s+"
    r"(?:ve[ií]culos?|camion[ei]tes?|caminhonetes?|pick[\s\-]?ups?|picapes?)\b",
    re.I)
# --- Tabelas de itens ------------------------------------------------------
# O valor unitário só é confiável quando a ARITMÉTICA DA LINHA FECHA. Duas formas:
#   A) "|01|12|R$ 7.999,00|R$ 95.988,00|"   -> qtd × meses × unit = total
#   B) "7.200  HORA  R$ 96,00  R$ 691.200,00" -> qtd × unit = total
# Fechando a conta, a semântica do 'unitário' fica provada, não suposta.
RE_TAB_A = re.compile(
    r"(\d{1,4})\s*[|]\s*(\d{1,3})\s*[|]\s*R\$\s*([\d.]+,\d{2})\s*[|]\s*R\$\s*([\d.]+,\d{2})")
RE_TAB_B = re.compile(
    r"([\d.]{1,9})\s+(HORA|M[EÊ]S|MES|MENSAL|MENSAIS|DI[AÁ]RIA|UNIDADE|SERVI[CÇ]O|KM|UN)\s+"
    r"R\$\s*([\d.]+,\d{2})\s+R\$\s*([\d.]+,\d{2})", re.I)
RE_LINHA_TAB = RE_TAB_B   # compat.
# "valor mensal de R$ 1.234,56" / "R$ 1.234,56 mensais"
RE_VALOR_MENSAL = re.compile(
    r"(?:valor\s+mensal(?:\s+de)?|mensalidade(?:\s+de)?|por\s+m[eê]s(?:\s+de)?)"
    r"[^\d R$]{0,15}R\$\s*([\d.]+,\d{2})", re.I)
RE_MENSAIS = re.compile(r"R\$\s*([\d.]+,\d{2})\s*\(?[^)]{0,60}\)?\s*mensa[il]", re.I)


def contexto(texto, pos, janela=110):
    ini = max(0, pos - janela)
    fim = min(len(texto), pos + janela)
    return " ".join(texto[ini:fim].split())


def achar_n_veiculos(texto):
    """Retorna (n, evidencia) ou (None, None). Prioriza 'sendo NN (extenso)'."""
    d = norm(texto)
    # 1) padrão mais forte: "sendo 03 (três) unidades"
    m = RE_SENDO.search(d)
    if m:
        n_dig = int(m.group(1))
        n_ext = NUM_EXTENSO.get(m.group(2).strip().lower())
        # dígito e extenso batendo = confirmação dupla
        if n_ext and n_ext == n_dig:
            return n_dig, contexto(d, m.start())
        return n_dig, contexto(d, m.start())
    # 2) "03 (três) caminhonetes" em qualquer lugar
    melhores = []
    for m in RE_QTD_VEIC.finditer(d):
        n_dig = int(m.group(1))
        n_ext = NUM_EXTENSO.get(m.group(2).strip().lower())
        if n_ext and n_ext == n_dig and 1 <= n_dig <= 200:
            melhores.append((n_dig, contexto(d, m.start())))
    if melhores:
        # o maior é o mais provável total da frota contratada
        n, ev = max(melhores, key=lambda x: x[0])
        return n, ev
    # 3) por extenso, sem dígito: "LOCAÇÃO DE UM VEICULO TIPO CAMIONETE"
    m = RE_EXTENSO_PURO.search(d)
    if m:
        n = NUM_EXTENSO.get(m.group(1).lower())
        if n:
            return n, contexto(d, m.start())
    return None, None


def _num(txt):
    """'7.200' -> 7200.0 (ponto é separador de milhar no Brasil)"""
    try:
        return float(txt.replace(".", "").replace(",", "."))
    except Exception:
        return None


def _fecha(a, b, tol=0.02):
    """A conta bate dentro da tolerância de arredondamento?"""
    if not a or not b:
        return False
    return abs(a - b) <= max(tol, abs(b) * 0.005)


def achar_tabela_precos(texto):
    """Extrai linhas de tabela de itens e SÓ aceita as que fecham a aritmética.
    Retorna dicts com 'mensal_por_veiculo' quando a linha permite deduzi-lo."""
    saida = []

    # --- Forma A: qtd | meses | unitário | total ---
    for m in RE_TAB_A.finditer(texto):
        qtd, meses = _num(m.group(1)), _num(m.group(2))
        unit, total = moeda_br(m.group(3)), moeda_br(m.group(4))
        if not all([qtd, meses, unit, total]):
            continue
        if _fecha(qtd * meses * unit, total) and 1 <= meses <= 120 and 1 <= qtd <= 200:
            saida.append({
                "forma": "qtd × meses × unitário = total",
                "quantidade": qtd, "meses": meses, "unidade": "MÊS",
                "unitario": unit, "total": total,
                "mensal_por_veiculo": unit,      # provado: unit é R$/veíc/mês
                "aritmetica": f"{qtd:g} × {meses:g} × {unit:,.2f} = {total:,.2f}",
                "evidencia": " ".join(m.group(0).split()),
            })

    # --- Forma B: qtd  UNIDADE  unitário  total ---
    for m in RE_TAB_B.finditer(texto):
        qtd = _num(m.group(1))
        unid = m.group(2).upper().replace("Ê", "E")
        unit, total = moeda_br(m.group(3)), moeda_br(m.group(4))
        if not all([qtd, unit, total]):
            continue
        if not _fecha(qtd * unit, total):
            continue
        linha = {
            "forma": "qtd × unitário = total",
            "quantidade": qtd, "meses": None, "unidade": unid,
            "unitario": unit, "total": total,
            "mensal_por_veiculo": None,
            "aritmetica": f"{qtd:g} × {unit:,.2f} = {total:,.2f}",
            "evidencia": " ".join(m.group(0).split()),
        }
        # unidade MÊS com qtd = nº de meses -> o unitário já é mensal (1 veículo)
        if unid in ("MES", "MENSAL", "MENSAIS") and 1 <= qtd <= 120:
            linha["meses"] = qtd
            linha["mensal_por_veiculo"] = unit
        saida.append(linha)

    return saida


def melhor_linha_tabela(tabela, n_veiculos=None):
    """A linha mais informativa: prioriza a que prova R$/veículo/mês."""
    provadas = [t for t in tabela if t.get("mensal_por_veiculo")]
    if provadas:
        return max(provadas, key=lambda t: t["mensal_por_veiculo"])
    return None


# ---------------------------------------------------------------------------
# RECONCILIAÇÃO ARITMÉTICA — o método mais forte que temos.
#
# Já sabemos pela API o valor global do contrato e os meses de vigência. Então,
# para cada valor em R$ que aparece no PDF, testamos:
#
#       valor_global ÷ candidato = k        (k inteiro?)
#       k ÷ meses_de_vigência    = n        (n inteiro e plausível?)
#
# Se as duas divisões fecham, o candidato É o preço mensal de UM veículo e n é
# a frota. Não depende da ordem das colunas, sobrevive a ruído de OCR e vale
# para qualquer layout de tabela.
#
# Ex. Caucaia: 507.600 ÷ 14.100 = 36 ; 36 ÷ 12 meses = 3 veículos.
# ---------------------------------------------------------------------------
RE_MOEDA = re.compile(r"R\$\s*([\d]{1,3}(?:\.\d{3})*,\d{2})")


def reconciliar_com_global(texto, valor_global, meses, tol=0.005):
    """Retorna lista de hipóteses {unitario, veiculos, meses, prova} ordenada
    da mais forte para a mais fraca."""
    if not valor_global or not meses or meses < 1:
        return []
    vistos, hipoteses = set(), []
    for m in RE_MOEDA.finditer(texto):
        v = moeda_br(m.group(1))
        if not v or v in vistos:
            continue
        vistos.add(v)
        # um veículo/mês fora desta faixa não é camionete
        if not (1000 <= v <= 200000) or v > valor_global:
            continue
        k = valor_global / v
        if abs(k - round(k)) > tol * max(1, k):
            continue
        k = round(k)
        if not (1 <= k <= 600):
            continue
        # k = veículos × meses. Testa o nº de meses da vigência.
        for ms in {meses, meses - 1, meses + 1}:
            if ms < 1 or k % ms != 0:
                continue
            n = k // ms
            # n == 1 NÃO é prova: 1 × meses × (global÷meses) = global é uma
            # identidade aritmética, verdadeira para qualquer contrato. Só
            # conta como prova quando o valor divide o global de um jeito que
            # revela uma frota (n >= 2).
            if n < 2 or n > 60:
                continue
            hipoteses.append({
                "unitario": v, "veiculos": n, "meses": ms,
                "prova": f"{n} veíc. × {ms} meses × R$ {v:,.2f} = "
                         f"R$ {valor_global:,.2f} (valor global do contrato)",
                "evidencia": contexto(texto, m.start(), 90),
            })
            break
    # a hipótese mais forte é a de maior valor unitário com menor frota
    hipoteses.sort(key=lambda h: (-h["unitario"], h["veiculos"]))
    return hipoteses


def achar_valor_mensal(texto):
    for rx in (RE_VALOR_MENSAL, RE_MENSAIS):
        m = rx.search(texto)
        if m:
            v = moeda_br(m.group(1))
            if v and 500 <= v <= 5_000_000:
                return v, contexto(texto, m.start())
    return None, None


# ------------------------------------------------------------------ pipeline
def processar(c):
    out = dict(c)
    out["pdf_status"] = "sem PDF publicado"
    pdf = baixar(c)
    if not pdf:
        return out

    texto, metodo = extrair_texto(pdf)
    out["pdf_metodo"] = metodo
    out["pdf_chars"] = len(texto)
    npag = paginas_pdf(pdf)
    out["pdf_paginas"] = npag
    out["pdf_chars_por_pagina"] = round(len(texto) / npag) if npag else None
    if len(texto.strip()) < 200:
        out["pdf_status"] = "PDF ilegível (sem camada de texto e OCR falhou)"
        return out
    out["pdf_status"] = "lido"
    # cobertura baixa = provável leitura parcial; não confiar em ausência de dado
    if npag and len(texto) / npag < 700:
        out["pdf_cobertura_baixa"] = (
            f"leitura parcial: {round(len(texto)/npag)} chars/página em {npag} págs — "
            f"o que não foi achado pode estar no trecho não lido")

    ok_obj, motivo_obj, tipo_obj = classificar_objeto(c, texto)
    out["objeto_ok"] = ok_obj
    out["objeto_motivo"] = motivo_obj
    out["tipo_veiculo"] = tipo_obj

    # --- 1. quantos veículos ---
    n, ev = achar_n_veiculos(texto)
    if n:
        out["pdf_n_veiculos"] = n
        out["pdf_evidencia_veiculos"] = ev

    # --- 2. tabela de preços (com aritmética validada) ---
    tab = achar_tabela_precos(texto)
    if tab:
        out["pdf_tabela"] = tab[:8]
        melhor = melhor_linha_tabela(tab, n)
        if melhor:
            out["pdf_unitario_mensal"] = melhor["mensal_por_veiculo"]
            out["pdf_unitario_aritmetica"] = melhor["aritmetica"]
            out["pdf_evidencia_unitario"] = melhor["evidencia"]
            out["pdf_unitario_forma"] = melhor["forma"]

    # --- 3. valor mensal explícito ---
    vm, evm = achar_valor_mensal(texto)
    if vm:
        out["pdf_valor_mensal"] = vm
        out["pdf_evidencia_mensal"] = evm

    # --- 4. reconciliação aritmética contra o valor global (mais forte) ---
    hips = reconciliar_com_global(texto, c.get("valor_global"),
                                  c.get("meses_vigencia"))
    if hips:
        # CUIDADO: em frota heterogênea (3 veíc. a R$7.999 + 1 a R$11.200) a
        # soma dos unitários também divide o global e gera hipótese falsa.
        # Só se aceita a hipótese que CONCORDA com a frota declarada no texto.
        casada = [h for h in hips if n and h["veiculos"] == n]
        if casada:
            h = casada[0]
            out["rec_confirma_frota"] = True
        elif n:
            # o PDF declara N veículos e nenhuma hipótese bate -> não usar
            out["rec_descartada"] = (
                f"PDF declara {n} veíc., mas a melhor decomposição aritmética dá "
                f"{hips[0]['veiculos']} — provável frota heterogênea. Ignorado.")
            return out
        else:
            h = hips[0]
            out["rec_confirma_frota"] = False
        out["rec_unitario"] = h["unitario"]
        out["rec_veiculos"] = h["veiculos"]
        out["rec_prova"] = h["prova"]
        out["rec_evidencia"] = h["evidencia"]
        out["rec_hipoteses"] = len(hips)

    return out


# --- Classificação do objeto -----------------------------------------------
# O pedido é CAMIONETE/PICK-UP 4x4. SUV, lancha, escavadeira, rabecão e afins
# entraram na primeira versão e sujaram a lista.
RE_PICKUP = re.compile(
    r"(camion[ei]te|caminhonete|pick[\s\-]?up|picape|"
    r"cabine\s+dupla|ca[cç]amba)", re.I)
RE_4X4_TXT = re.compile(r"(\b4\s?x\s?4\b|\b4wd\b|tra[cç][aã]o\s+(4\s?x\s?4|integral))", re.I)
RE_NAO_PICKUP = re.compile(
    r"\b(lancha|embarca[cç][aã]o|barco|voadeira|rabec[aã]o|"
    r"retroescavadeira|escavadeira|p[aá]\s+carregadeira|motoniveladora|"
    r"trator|[oô]nibus|micro[\s\-]?[oô]nibus|\bvan\b|furg[aã]o|"
    r"ambul[aâ]ncia|motocicleta|caminh[aã]o)\b", re.I)


RE_SUV = re.compile(r"\bsuv\b|utilit[aá]rio\s+esportivo|trailblazer|hilux\s?sw4|"
                    r"\bsw4\b|pajero|land\s?cruiser", re.I)


def classificar_objeto(c, texto=""):
    """Devolve (ok, motivo, tipo).

    O julgamento é feito sobre o TEXTO INTEIRO do contrato, não só sobre o
    resumo da API: o resumo costuma vir truncado e omitir a tração, o que
    descartava contratos legítimos de 4x4.
    """
    base = norm((c.get("objeto") or "") + " " + (c.get("item_referencia") or ""))
    corpo = norm(texto)
    tudo = base + " " + corpo

    tem_pickup = bool(RE_PICKUP.search(tudo))
    tem_4x4 = bool(RE_4X4_TXT.search(tudo))
    tem_suv = bool(RE_SUV.search(tudo))
    outros = RE_NAO_PICKUP.search(base)   # descarte só pelo objeto, não pelo corpo

    if not tem_4x4:
        return False, "sem menção a tração 4x4 em nenhuma parte do contrato", "-"
    if tem_pickup:
        tipo = "camionete/pick-up 4x4"
    elif tem_suv:
        # SUV 4x4 não é camionete, mas serve de referência de preço — entra
        # marcado, para você filtrar.
        tipo = "SUV 4x4 (não é camionete)"
    else:
        return False, "4x4 citado, mas sem camionete/pick-up/SUV identificável", "-"
    if outros:
        return True, f"ATENÇÃO: contrato misto — o objeto também inclui '{outros.group(0)}'", tipo
    return True, "", tipo


def recalcular(c):
    """Recalcula R$/veículo/mês. Hierarquia de confiança:
       1. Linha de tabela do PDF cuja aritmética fecha  -> PROVADO
       2. Valor mensal explícito no PDF ÷ nº de veíc. do PDF
       3. valorParcela do PNCP ÷ nº de veíc. do PDF
       4. valorParcela / (global÷meses) sem nº de veículos -> estimativa
    """
    TETO = 60000.0
    n_pdf = c.get("pdf_n_veiculos")
    n_api = c.get("veiculos_estimados")
    meses = c.get("meses_vigencia")
    fonte, tier, por_veic = [], 3, None
    mensal = c.get("mensal_contrato")

    # nº de veículos: quando PDF e objeto divergem, usa-se o MAIOR.
    # Errar para mais baixa o R$/veículo e evita afirmar que um contrato passa
    # do piso quando não passa. Divergência quase sempre = frota mista que um
    # dos dois textos não enumerou por inteiro.
    if n_pdf and n_api and n_pdf != n_api:
        n = max(n_pdf, n_api)
        c["veiculos_divergencia"] = (
            f"contagem divergente (PDF={n_pdf}, objeto={n_api}); adotado {n} "
            f"por ser a estimativa conservadora")
    else:
        n = n_pdf or n_api

    # ---- NÍVEL 1: tabela de itens do PDF com aritmética validada ----
    # Mais forte que a reconciliação: a linha da tabela diz explicitamente
    # quantos, por quantos meses e a que preço. Vem primeiro de propósito —
    # em frota heterogênea a reconciliação erra e a tabela acerta.
    if c.get("pdf_unitario_mensal"):
        por_veic = c["pdf_unitario_mensal"]
        fonte.append(f"PDF, tabela de itens: {c['pdf_unitario_aritmetica']} "
                     f"[{c['pdf_unitario_forma']}]")
        if c.get("rec_unitario") and abs(c["rec_unitario"] - por_veic) > 1:
            fonte.append(f"(reconciliação sugeriu R$ {c['rec_unitario']:,.2f}; "
                         f"prevalece a tabela)")
        c["veiculos_final"] = n
        c["mensal_final"] = round(mensal, 2) if mensal else None
        c["por_veiculo_final"] = round(por_veic, 2)
        c["tier_final"] = 1 if por_veic <= TETO else 3
        if por_veic > TETO:
            fonte.append(f"R$ {por_veic:,.0f}/mês é frota, não 1 veículo")
        c["fonte_final"] = " | ".join(fonte)
        return c

    # ---- NÍVEL 2: reconciliação aritmética contra o valor global ----
    # n × meses × unitário = valor global. Fechando exato E concordando com a
    # frota declarada, está provado.
    if c.get("rec_unitario"):
        c["veiculos_final"] = c["rec_veiculos"]
        c["mensal_final"] = round(c["rec_unitario"] * c["rec_veiculos"], 2)
        c["por_veiculo_final"] = c["rec_unitario"]
        confirmado = c.get("rec_confirma_frota")
        c["tier_final"] = 1 if confirmado else 2
        c["fonte_final"] = ("PROVA ARITMÉTICA no PDF: " + c["rec_prova"] +
                            ("; frota confirmada no texto do PDF" if confirmado
                             else f"; frota não declarada, "
                                  f"{c.get('rec_hipoteses',1)} decomposições possíveis"))
        if c["por_veiculo_final"] > TETO:
            c["tier_final"] = 3
        return c

    if c.get("rec_descartada"):
        fonte.append(c["rec_descartada"])

    # ---- NÍVEIS 3-4 ----
    if c.get("veiculos_divergencia"):
        fonte.append(c["veiculos_divergencia"])
    elif n_pdf:
        fonte.append(f"PDF declara {n_pdf} veíc.")
    elif n_api:
        fonte.append(f"objeto declara {n_api} veíc.")

    if c.get("pdf_valor_mensal"):
        mensal = c["pdf_valor_mensal"]
        fonte.append(f"PDF declara mensal R$ {mensal:,.2f}")
        mensal_ok = True
    elif c.get("mensal_declarado_pelo_pncp"):
        fonte.append("valorParcela declarado no PNCP")
        mensal_ok = True
    elif mensal:
        fonte.append(f"INFERIDO: global ÷ {meses} meses")
        mensal_ok = False
    else:
        mensal_ok = False

    # se a tabela do PDF está em HORA/KM, o unitário dela NÃO é mensal — avisa
    unidades = {t["unidade"] for t in (c.get("pdf_tabela") or [])}
    if unidades & {"HORA", "KM"}:
        fonte.append("ATENÇÃO: PDF precifica por " + "/".join(sorted(unidades & {"HORA", "KM"})))

    if mensal and n:
        por_veic = mensal / n
        tier = 2
    elif mensal:
        # NÃO assumir 1 veículo. Essa premissa nunca é neutra: infla o preço
        # por um fator igual ao tamanho da frota, e toda falha de leitura
        # virava um "aprovado". Sem saber a frota, o valor por veículo é
        # indeterminado — e indeterminado não entra na lista.
        por_veic = None
        c["mensal_sem_frota"] = round(mensal, 2)
        fonte.append(f"INDETERMINADO: contrato custa R$ {mensal:,.2f}/mês mas nem a "
                     f"API nem o PDF dizem quantos veículos cobre. Se for 1, passa "
                     f"do piso; se for frota, não. Conferir no PDF.")
        tier = 3
    elif c.get("mensal_por_veiculo"):
        por_veic = c["mensal_por_veiculo"]
        fonte.append("só dado de ata")
        tier = 3

    if por_veic and por_veic > TETO:
        fonte.append(f"R$ {por_veic:,.0f}/mês é frota, não 1 veículo")
        tier = 3

    c["veiculos_final"] = n
    c["mensal_final"] = round(mensal, 2) if mensal else None
    c["por_veiculo_final"] = round(por_veic, 2) if por_veic else None
    c["tier_final"] = tier
    c["fonte_final"] = " | ".join(fonte) if fonte else "sem dados"
    return c


def main():
    limite = None
    if "--limite" in sys.argv:
        limite = int(sys.argv[sys.argv.index("--limite") + 1])

    d = json.load(open(IN_JSON, encoding="utf-8"))
    todos = d["aprovados"] + d["sem_itens_publicados"]
    if limite:
        todos = todos[:limite]

    print(f"[PDF] processando {len(todos)} contratos com {WORKERS} workers...")
    t0, feitos = time.time(), []
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = [ex.submit(processar, c) for c in todos]
        for n, f in enumerate(as_completed(futs), 1):
            try:
                feitos.append(f.result())
            except Exception as e:
                print("  !", e)
            if n % 20 == 0:
                print(f"  ... {n}/{len(todos)} ({time.time()-t0:.0f}s)")

    feitos = [recalcular(c) for c in feitos]

    lidos = sum(1 for c in feitos if c.get("pdf_status") == "lido")
    com_n = sum(1 for c in feitos if c.get("pdf_n_veiculos"))
    ocr = sum(1 for c in feitos if c.get("pdf_metodo") == "ocr")
    print(f"\n  PDFs lidos: {lidos}/{len(feitos)} (OCR: {ocr})")
    print(f"  nº de veículos extraído do PDF: {com_n}")

    # --- critérios de ENTRADA na lista principal ---
    # Todos cumulativos. Um pipeline que lê o contrato assinado não pode
    # aprovar contrato cujo contrato não foi lido.
    # Três baldes por GRAU DE CERTEZA, em vez de um sim/não que joga fora
    # candidato bom junto com lixo.
    #
    #   PROVADO       - a aritmética do próprio contrato fecha
    #   PROVAVEL      - frota declarada no texto + valor mensal coerente
    #   INDETERMINADO - mensal conhecido, frota não; passa SE for 1 veículo
    PISO = d["piso_unitario"]

    def classificar(c):
        if c.get("pdf_status") != "lido":
            return "descartado", "contrato não pôde ser lido"
        if not c.get("objeto_ok"):
            return "descartado", c.get("objeto_motivo") or "não é camionete 4x4"
        if c.get("tier_final") == 3 and (c.get("por_veiculo_final") or 0) > 60000:
            return "descartado", "valor é de frota/lote, não de 1 veículo"

        v = c.get("por_veiculo_final")
        provado = bool(c.get("pdf_unitario_mensal") or c.get("rec_unitario"))

        if v and provado:
            return ("provado" if v > PISO else "descartado",
                    "aritmética fecha" if v > PISO else f"provado, mas R$ {v:,.2f} < piso")
        if v and c.get("veiculos_final"):
            return ("provavel" if v > PISO else "descartado",
                    "frota declarada + mensal" if v > PISO
                    else f"R$ {v:,.2f} < piso")
        # frota desconhecida: só interessa se, sendo 1 veículo, passaria
        m = c.get("mensal_sem_frota") or c.get("mensal_contrato")
        if m and m > PISO:
            return "indeterminado", (f"contrato custa R$ {m:,.2f}/mês; passa do piso "
                                     f"SE for 1 veículo — conferir no PDF")
        return "descartado", "abaixo do piso ou sem dados"

    for c in feitos:
        c["balde"], c["balde_motivo"] = classificar(c)

    ordem = lambda x: -(x.get("por_veiculo_final") or x.get("mensal_sem_frota")
                        or x.get("mensal_contrato") or 0)
    provados = sorted([c for c in feitos if c["balde"] == "provado"], key=ordem)
    provaveis = sorted([c for c in feitos if c["balde"] == "provavel"], key=ordem)
    indeterm = sorted([c for c in feitos if c["balde"] == "indeterminado"], key=ordem)
    descart = sorted([c for c in feitos if c["balde"] == "descartado"], key=ordem)

    aprov = provados + provaveis
    revisar = indeterm + descart
    d["provados"], d["provaveis"] = provados, provaveis
    d["indeterminados"], d["descartados"] = indeterm, descart

    d["aprovados"], d["sem_itens_publicados"] = aprov, revisar
    d["pdf_stats"] = {"lidos": lidos, "ocr": ocr, "n_veiculos_extraidos": com_n,
                      "total": len(feitos)}
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)

    t1 = 0
    print(f"\n{'='*70}")
    print(f"PROVADOS: {len(provados)} | PROVAVEIS: {len(provaveis)} | INDETERMINADOS: {len(indeterm)} | descartados: {len(descart)}")
    print(f"Revisar: {len(revisar)} | Tempo: {time.time()-t0:.0f}s")
    print("=" * 70)


if __name__ == "__main__":
    main()
