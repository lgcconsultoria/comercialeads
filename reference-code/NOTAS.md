# Código de referência — leia antes de portar

Estes três arquivos foram construídos e **validados contra a API real do PNCP**
antes deste projeto. Eles não são o produto final — são o **motor comprovado** que
você deve adaptar para gravar no Supabase. Não reescreva do zero; a lógica de
armadilha (ver `docs/04-api-pncp-referencia.md`) já está aqui.

## Arquivos

### `pncp_busca.py` — busca + enriquecimento pela API
- Busca multi-termo com paginação e dedup por `numero_controle_pncp`.
- Desce contrato → compra → itens → arquivos (PDF).
- Cache de rede em disco por URL (evita rechamar a API).
- Filtro de relevância e de vigência.
- **Já trata:** valor unitário que é lote, `valorParcela` incoerente, contagem de
  veículos por regex, meses de vigência calculados das datas.
- **Porte para:** `collector/pncp_client.py` + `collector/enrich.py`. Troque a
  gravação em JSON (`OUT_JSON`) por `upsert` no Supabase (`collector/db.py`).

### `pncp_pdf.py` — leitura do contrato assinado
- Detecta formato por magic bytes (PDF/RTF/DOC/DOCX/ZIP).
- `pdftotext` e, para digitalizados, OCR (`pdftoppm` + `tesseract`).
- Parser de tabela de itens que **prova o valor unitário pela aritmética**
  (`qtd × meses × unitário = global`) e reconciliação contra o valor global.
- Classificação de objeto (é camionete 4x4? SUV? outro?).
- **Porte para:** `collector/pdf_reader.py`. Mantenha o cache página-a-página do
  OCR e o `OMP_THREAD_LIMIT=1` (sem isso o OCR fica lento e/ou vazio).

### `verificados.py` — exemplo de saída validada
- Estrutura de dados de contratos lidos e conferidos manualmente (com o trecho do
  contrato que prova cada valor). Serve de **referência do formato** e de conjunto de
  teste: seu coletor, rodando nesses mesmos contratos, deve reproduzir estes números.

## Dependências de sistema do leitor de PDF

```bash
# Debian/Ubuntu
apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-por libreoffice
pip install striprtf python-docx
```

`poppler-utils` = `pdftotext`, `pdftoppm`, `pdfinfo`. `tesseract-ocr-por` = idioma
português para o OCR (no ambiente onde isto foi validado só havia `eng`; instale o
`por` para melhor qualidade). `libreoffice` converte DOC/DOCX/RTF quando preciso.

## Como adaptar (resumo)

1. Trocar `contratos_4x4.json` / XLSX por chamadas ao Supabase (`db.py` com upsert
   idempotente por `numero_controle_pncp` e CNPJ).
2. Parametrizar os termos e filtros por **perfil de captação** (tabela
   `perfis_captacao`), em vez de constantes no topo do arquivo.
3. Extrair o CNPJ + razão social da empresa do **detalhe do contrato**
   (`niFornecedor`, `nomeRazaoSocialFornecedor`) e gravar em `empresas`.
4. Ligar `analisar_pdf` do perfil ao estágio de PDF (só baixa/le quando pedido).
5. Emitir `lead_eventos` na primeira vez que um contrato aparece.

> As constantes de caminho (`OUT_JSON`, `CACHE`, etc.) e o `PISO_UNITARIO` são do
> uso original (pesquisa de camionete 4x4). No produto, isso vira configuração por
> perfil. Use a lógica, não os valores fixos.
