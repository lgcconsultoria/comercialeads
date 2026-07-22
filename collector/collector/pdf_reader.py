"""Estágio 3 — leitura do contrato assinado (PDF/RTF/DOC/ZIP + OCR).

Porta de ``reference-code/pncp_pdf.py``. Só roda quando o perfil pede
(``analisar_pdf = true``) — é o estágio caro. Resgata do texto o que a API não
declara e o prova pela aritmética:

  1. quantas unidades   -> "sendo 03 (três) unidades"
  2. valor unitário     -> tabela cuja conta fecha, ou reconciliação com o global

Cada achado vem com o TRECHO que o sustenta (coluna ``evidencia`` em contratos).

Armadilhas já tratadas (doc 04): anexo que não é PDF (magic bytes), PDF
digitalizado (OCR página a página, ``OMP_THREAD_LIMIT=1``, ler até ~14 páginas),
"unitário" que é o lote inteiro (só aceita valor cuja aritmética fecha; exige
``n >= 2`` para não cair na identidade trivial ``1 × meses × mensal = global``).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request

from .config import settings
from .textutil import moeda_br, norm, num

# ---- cache pesado (PDFs e textos), fora da pasta de entrega ----
_PDF_DIR = os.path.join(settings.cache_dir, "pdfs")
_TXT_DIR = os.path.join(settings.cache_dir, "pdftxt")
# idioma do tesseract: 'por' dá muito melhor resultado; cai para 'eng' se faltar
_OCR_LANG = os.environ.get("OCR_LANG", "por+eng")

NUM_EXTENSO = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5,
    "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12,
    "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16,
    "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20,
}


# ---------------------------------------------------------- download + texto
def baixar(url: str, chave: str) -> str | None:
    """Baixa o anexo para o cache. ``chave`` = numero_controle_pncp (nome do arquivo)."""
    if not url:
        return None
    os.makedirs(_PDF_DIR, exist_ok=True)
    fn = os.path.join(_PDF_DIR, chave.replace("/", "-") + ".bin")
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


def detectar_formato(caminho: str) -> str:
    """O PNCP serve o anexo em PDF, RTF, DOC, DOCX ou ZIP — e a extensão mente.
    Detecta pelos magic bytes."""
    with open(caminho, "rb") as f:
        cab = f.read(8)
    if cab.startswith(b"%PDF"):
        return "pdf"
    if cab.startswith(b"{\\rtf"):
        return "rtf"
    if cab.startswith(b"PK\x03\x04"):
        return "zip"  # docx/xlsx/zip
    if cab.startswith(b"\xd0\xcf\x11\xe0"):
        return "doc"  # OLE2 (doc/xls antigos)
    return "desconhecido"


def _ocr_pdf(pdf: str, paginas: int, dpi: int = 150) -> str:
    """OCR de PDF digitalizado. Dir temporário exclusivo por chamada (senão as
    threads apagam as imagens umas das outras). ``OMP_THREAD_LIMIT=1`` evita que
    cada tesseract abra N threads e os workers briguem por CPU. 150 dpi entrega o
    mesmo texto que 300 em ~25% menos tempo."""
    tmp = tempfile.mkdtemp(prefix="ocr_")
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    try:
        subprocess.run(
            ["pdftoppm", "-r", str(dpi), "-png", "-f", "1", "-l", str(paginas), pdf,
             os.path.join(tmp, "pg")],
            capture_output=True, timeout=240,
        )
        partes = []
        for img in sorted(os.listdir(tmp)):
            texto_img = _tesseract(os.path.join(tmp, img), env)
            partes.append(texto_img)
        return "\n".join(partes)
    except Exception:
        return ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _tesseract(img: str, env: dict) -> str:
    """Roda o tesseract; se o idioma configurado faltar, cai para 'eng'."""
    for lang in (_OCR_LANG, "eng"):
        try:
            r = subprocess.run(
                ["tesseract", img, "-", "-l", lang, "--psm", "6",
                 "-c", "preserve_interword_spaces=1"],
                capture_output=True, timeout=180, env=env,
            )
            if r.returncode == 0:
                return r.stdout.decode("utf-8", errors="replace")
        except Exception:
            continue
    return ""


def _via_libreoffice(caminho: str) -> str:
    """Converte doc/docx/rtf para txt via LibreOffice headless."""
    tmp = tempfile.mkdtemp(prefix="lo_")
    try:
        subprocess.run(
            ["soffice", "--headless", "--norestore",
             f"-env:UserInstallation=file://{tmp}/prof",
             "--convert-to", "txt:Text", "--outdir", tmp, caminho],
            capture_output=True, timeout=180,
        )
        for f in os.listdir(tmp):
            if f.endswith(".txt"):
                return open(os.path.join(tmp, f), encoding="utf-8", errors="replace").read()
    except Exception:
        pass
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ""


def paginas_pdf(caminho: str) -> int | None:
    try:
        r = subprocess.run(["pdfinfo", caminho], capture_output=True, timeout=30)
        m = re.search(r"Pages:\s+(\d+)", r.stdout.decode("utf-8", errors="replace"))
        return int(m.group(1)) if m else None
    except Exception:
        return None


def extrair_texto(caminho: str, ocr_paginas: int = 14) -> tuple[str, str]:
    """Extrai texto de qualquer formato que o PNCP entregue. Retorna (texto, metodo).

    ``ocr_paginas=14``: a tabela de itens (QTD + preço) costuma estar na página
    3-6, depois das cláusulas. OCR de 2 páginas perde o dado."""
    os.makedirs(_TXT_DIR, exist_ok=True)
    txt_fn = os.path.join(_TXT_DIR, os.path.basename(caminho) + ".txt")
    if os.path.exists(txt_fn):
        return open(txt_fn, encoding="utf-8", errors="replace").read(), "cache"

    fmt = detectar_formato(caminho)
    texto, metodo = "", fmt

    if fmt == "pdf":
        try:
            texto = subprocess.run(
                ["pdftotext", "-layout", caminho, "-"], capture_output=True, timeout=90
            ).stdout.decode("utf-8", errors="replace")
        except Exception:
            texto = ""
        # ~2.000+ chars/página num contrato; bem abaixo = camada de texto parcial
        # (capa digital + miolo escaneado) -> OCR entra mesmo havendo "algum" texto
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
        try:
            import docx

            doc = docx.Document(caminho)
            texto = "\n".join(p.text for p in doc.paragraphs)
            for t in doc.tables:  # tabelas do docx: onde costuma estar o preço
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
RE_SENDO = re.compile(
    r"sendo\s+(\d{1,3})\s*\(([a-zç~ãéê ]{2,20})\)\s*"
    r"(unidades?|ve[ií]culos?|camion[ei]tes?|caminhonetes?|pick[\s\-]?ups?|picapes?)",
    re.I,
)
RE_QTD_UNID = re.compile(
    r"\b(\d{1,3})\s*\(\s*([a-zç~ãéê ]{2,20})\s*\)\s*"
    r"(ve[ií]culos?|camion[ei]tes?|caminhonetes?|pick[\s\-]?ups?|picapes?|unidades?)\b",
    re.I,
)
# Tabelas de itens — o unitário só vale quando a ARITMÉTICA DA LINHA FECHA:
#   A) "|01|12|R$ 7.999,00|R$ 95.988,00|"     -> qtd × meses × unit = total
#   B) "7.200  HORA  R$ 96,00  R$ 691.200,00" -> qtd × unit = total
RE_TAB_A = re.compile(
    r"(\d{1,4})\s*[|]\s*(\d{1,3})\s*[|]\s*R\$\s*([\d.]+,\d{2})\s*[|]\s*R\$\s*([\d.]+,\d{2})"
)
RE_TAB_B = re.compile(
    r"([\d.]{1,9})\s+(HORA|M[EÊ]S|MES|MENSAL|MENSAIS|DI[AÁ]RIA|UNIDADE|SERVI[CÇ]O|KM|UN)\s+"
    r"R\$\s*([\d.]+,\d{2})\s+R\$\s*([\d.]+,\d{2})",
    re.I,
)
RE_VALOR_MENSAL = re.compile(
    r"(?:valor\s+mensal(?:\s+de)?|mensalidade(?:\s+de)?|por\s+m[eê]s(?:\s+de)?)"
    r"[^\d R$]{0,15}R\$\s*([\d.]+,\d{2})",
    re.I,
)
RE_MENSAIS = re.compile(r"R\$\s*([\d.]+,\d{2})\s*\(?[^)]{0,60}\)?\s*mensa[il]", re.I)
RE_MOEDA = re.compile(r"R\$\s*([\d]{1,3}(?:\.\d{3})*,\d{2})")


def contexto(texto: str, pos: int, janela: int = 110) -> str:
    ini = max(0, pos - janela)
    fim = min(len(texto), pos + janela)
    return " ".join(texto[ini:fim].split())


def achar_n_unidades(texto: str):
    """Retorna (n, evidencia) ou (None, None). Prioriza 'sendo NN (extenso)'."""
    d = norm(texto)
    m = RE_SENDO.search(d)
    if m:
        return int(m.group(1)), contexto(d, m.start())
    melhores = []
    for m in RE_QTD_UNID.finditer(d):
        n_dig = int(m.group(1))
        n_ext = NUM_EXTENSO.get(m.group(2).strip().lower())
        if n_ext and n_ext == n_dig and 1 <= n_dig <= 200:  # dígito + extenso batendo
            melhores.append((n_dig, contexto(d, m.start())))
    if melhores:
        n, ev = max(melhores, key=lambda x: x[0])  # o maior = total da frota
        return n, ev
    return None, None


def _fecha(a, b, tol: float = 0.02) -> bool:
    if not a or not b:
        return False
    return abs(a - b) <= max(tol, abs(b) * 0.005)


def achar_tabela_precos(texto: str) -> list[dict]:
    """Linhas de tabela cuja aritmética fecha. Só essas provam o unitário."""
    saida = []
    for m in RE_TAB_A.finditer(texto):
        qtd, meses = num(m.group(1)), num(m.group(2))
        unit, total = moeda_br(m.group(3)), moeda_br(m.group(4))
        if not all([qtd, meses, unit, total]):
            continue
        if _fecha(qtd * meses * unit, total) and 1 <= meses <= 120 and 1 <= qtd <= 200:
            saida.append({
                "forma": "qtd × meses × unitário = total", "quantidade": qtd,
                "meses": meses, "unidade": "MÊS", "unitario": unit, "total": total,
                "mensal_por_unidade": unit,
                "aritmetica": f"{qtd:g} × {meses:g} × {unit:,.2f} = {total:,.2f}",
                "evidencia": " ".join(m.group(0).split()),
            })
    for m in RE_TAB_B.finditer(texto):
        qtd = num(m.group(1))
        unid = m.group(2).upper().replace("Ê", "E")
        unit, total = moeda_br(m.group(3)), moeda_br(m.group(4))
        if not all([qtd, unit, total]) or not _fecha(qtd * unit, total):
            continue
        linha = {
            "forma": "qtd × unitário = total", "quantidade": qtd, "meses": None,
            "unidade": unid, "unitario": unit, "total": total,
            "mensal_por_unidade": None,
            "aritmetica": f"{qtd:g} × {unit:,.2f} = {total:,.2f}",
            "evidencia": " ".join(m.group(0).split()),
        }
        if unid in ("MES", "MENSAL", "MENSAIS") and 1 <= qtd <= 120:
            linha["meses"] = qtd
            linha["mensal_por_unidade"] = unit  # qtd = nº de meses -> unit já é mensal
        saida.append(linha)
    return saida


def reconciliar_com_global(texto: str, valor_global, meses, tol: float = 0.005) -> list[dict]:
    """Para cada R$ no PDF testa ``global ÷ cand = k`` inteiro e ``k ÷ meses = n``
    inteiro plausível. Se as duas fecham, ``cand`` é o mensal de 1 unidade e ``n``
    é a frota. Exige ``n >= 2`` (n=1 é identidade trivial). Ordena da hipótese mais
    forte (maior unitário, menor frota) para a mais fraca."""
    if not valor_global or not meses or meses < 1:
        return []
    vistos, hipoteses = set(), []
    for m in RE_MOEDA.finditer(texto):
        v = moeda_br(m.group(1))
        if not v or v in vistos:
            continue
        vistos.add(v)
        if not (1000 <= v <= 200000) or v > valor_global:
            continue
        k = valor_global / v
        if abs(k - round(k)) > tol * max(1, k):
            continue
        k = round(k)
        if not (1 <= k <= 600):
            continue
        for ms in {meses, meses - 1, meses + 1}:
            if ms < 1 or k % ms != 0:
                continue
            n = k // ms
            if n < 2 or n > 60:  # n=1 não prova nada; n absurdo tampouco
                continue
            hipoteses.append({
                "unitario": v, "unidades": n, "meses": ms,
                "prova": f"{n} un. × {ms} meses × R$ {v:,.2f} = "
                         f"R$ {valor_global:,.2f} (valor global do contrato)",
                "evidencia": contexto(texto, m.start(), 90),
            })
            break
    hipoteses.sort(key=lambda h: (-h["unitario"], h["unidades"]))
    return hipoteses


def analisar(contrato: dict) -> dict:
    """Analisa o PDF de um contrato já enriquecido e devolve os campos de PDF
    prontos para gravar em ``contratos`` (veiculos_apurados, valor_unitario_mensal,
    fonte_valor, evidencia, pdf_url). Nunca levanta exceção: um PDF ilegível marca
    ``fonte_valor='PDF ilegível'`` e segue (falha isolada, CLAUDE.md §arquitetura)."""
    out = {"pdf_url": contrato.get("pdf_principal")}
    try:
        pdf = baixar(contrato.get("pdf_principal"), contrato["numero_controle_pncp"])
        if not pdf:
            out["fonte_valor"] = "sem PDF publicado"
            return out
        texto, metodo = extrair_texto(pdf)
        if len(texto.strip()) < 200:
            out["fonte_valor"] = "PDF ilegível (sem texto e OCR falhou)"
            return out

        n, ev_n = achar_n_unidades(texto)
        tab = achar_tabela_precos(texto)
        provadas = [t for t in tab if t.get("mensal_por_unidade")]
        melhor = max(provadas, key=lambda t: t["mensal_por_unidade"]) if provadas else None

        # nível 1 — tabela de itens cuja aritmética fecha (mais forte que reconciliar)
        if melhor:
            out.update(
                veiculos_apurados=n,
                valor_unitario_mensal=round(melhor["mensal_por_unidade"], 2),
                fonte_valor=f"PDF tabela ({metodo}): {melhor['aritmetica']}",
                evidencia=melhor["evidencia"],
            )
            return out

        # nível 2 — reconciliação aritmética contra o valor global
        hips = reconciliar_com_global(
            texto, contrato.get("valor_global"), contrato.get("meses_vigencia")
        )
        if hips:
            casada = [h for h in hips if n and h["unidades"] == n]
            if casada:
                h = casada[0]
            elif n:  # PDF declara N mas nenhuma hipótese bate -> não afirmar
                out.update(veiculos_apurados=n, fonte_valor="PDF: frota heterogênea, unitário não conclusivo",
                           evidencia=ev_n)
                return out
            else:
                h = hips[0]
            out.update(
                veiculos_apurados=h["unidades"],
                valor_unitario_mensal=round(h["unitario"], 2),
                fonte_valor="reconciliação aritmética: " + h["prova"],
                evidencia=h["evidencia"],
            )
            return out

        # sem prova; registra o que achou de nº de unidades
        if n:
            out.update(veiculos_apurados=n, fonte_valor=f"PDF ({metodo}): {n} unidades; unitário não provado",
                       evidencia=ev_n)
        else:
            out["fonte_valor"] = f"PDF lido ({metodo}), sem unitário provável"
        return out
    except Exception as e:  # falha isolada — nunca derruba a rodada
        out["fonte_valor"] = f"erro ao analisar PDF: {e}"
        return out
