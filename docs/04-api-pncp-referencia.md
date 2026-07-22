# 04 — Referência da API do PNCP (conhecimento validado)

> **Este é o documento mais valioso do pacote.** Tudo aqui foi testado contra a API
> real do PNCP e auditado. Cada armadilha listada custou horas para descobrir. Leia
> antes de escrever o coletor. O código em `reference-code/` implementa tudo isto.

## Endpoints

Base de busca (o que alimenta a listagem do site):

```
GET https://pncp.gov.br/api/search/
    ?q=<termo>
    &tipos_documento=contrato        # contrato | edital | ata
    &status=vigente                  # vigente | (vazio = todos)
    &ordenacao=-data
    &pagina=1
    &tam_pagina=50
```

Retorna `{ "items": [...], "total": N }`. Cada item traz `numero_controle_pncp`,
`orgao_*`, `uf`, `municipio`, `valor_global`, `data_assinatura`,
`data_inicio_vigencia`, `data_fim_vigencia`, `modalidade_licitacao_nome`,
`item_url`, etc.

Base de dados oficial (detalhe, itens, arquivos):

```
# detalhe do contrato
GET https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{seq}

# arquivos do contrato (PDF/RTF/DOC/ZIP...)
GET https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/contratos/{ano}/{seq}/arquivos

# itens da licitação vinculada (traz valor unitário)
GET https://pncp.gov.br/api/pncp/v1/orgaos/{cnpj}/compras/{ano}/{seq}/itens

# resultado homologado de um item
GET .../compras/{ano}/{seq}/itens/{numeroItem}/resultados
```

### Como navegar contrato → compra → itens → PDF

1. O `numero_controle_pncp` do contrato tem o formato
   `CNPJ-2-SEQUENCIAL/ANO` (ex.: `07616162000106-2-000390/2025`). O `2` indica
   "contrato".
2. O detalhe do contrato traz `numeroControlePncpCompra`
   (`CNPJ-1-SEQUENCIAL/ANO`, o `1` = compra/licitação). Use-o para chamar `/itens`.
3. `/arquivos` devolve a lista de anexos; o primeiro costuma ser o contrato assinado.

Parser do controle: `"CNPJ-tipo-SEQ/ANO"` → `(cnpj, int(seq), int(ano))`.

## Filtros que o produto precisa

| Filtro do usuário | Onde aplicar |
|---|---|
| valor mín/máx | `valor_global` do item de busca (confирmar no detalhe) |
| objeto | termo `q=` na busca + filtro fino no `objeto`/itens |
| UF | campo `uf` do item |
| **data de assinatura** | `data_assinatura` (**filtrar no nosso banco**, não na API — a busca do PNCP não expõe filtro de data de assinatura de forma confiável; capture tudo e filtre no Postgres) |
| vigente | `status=vigente` na busca **e/ou** `data_fim_vigencia >= hoje` |
| empresa (CNPJ) | vem no **detalhe** (`niFornecedor`, `nomeRazaoSocialFornecedor`) — a busca não traz o fornecedor; é preciso descer ao detalhe |

> **Importante:** a listagem de busca **não traz o CNPJ da empresa contratada**.
> Para identificar o lead (a empresa), é obrigatório chamar o **detalhe do
> contrato**, que tem `niFornecedor` (CNPJ) e `nomeRazaoSocialFornecedor`. O coletor
> já faz isso no estágio de enriquecimento.

## Estratégia de busca por termos

Órgãos escrevem o mesmo objeto de formas diferentes. Rode **vários termos** e
deduplique por `numero_controle_pncp`. Exemplo de conjunto para locação de veículos:
`"locação de veículos"`, `"locação de veículos sem motorista"`,
`"locação de veículo sem condutor"`, `"camionete 4x4"`, `"caminhonete 4x4"`,
`"pick-up 4x4"`. Pagine cada termo até `pagina*tam >= total`.

## ⚠️ ARMADILHAS (todas confirmadas na prática)

### 1. O "valor unitário" da API costuma ser o LOTE inteiro
Em registro de preços, `valorUnitarioHomologado`/`valorUnitarioEstimado` do item da
licitação frequentemente é o **total do lote/ano**, não o preço de uma unidade.
> Caso real: Caucaia/CE publica R$ 1.071.600 "unitário/mês" — é o lote inteiro
> (~25 veículos). O contrato real é R$ 42.300/mês por uma picape.

**Nunca** use esse campo como preço unitário sem validar. Use como referência apenas.

### 2. A API NÃO diz quantas unidades o contrato cobre
`valor_global` é o total; o número de itens/veículos/unidades só aparece no **texto
do PDF** ("sendo 03 (três) unidades", ou na tabela de itens). Sem isso, "valor por
unidade" é indeterminado. Se o perfil precisa do valor unitário, **tem que ler o
PDF** (ver estágio de PDF abaixo).

### 3. `valorParcela` pode ser incoerente
Muitos órgãos lançam `numeroParcelas = 1` com `valorParcela = valor total`. Só use
`valorParcela` como mensalidade se `valorParcela × numeroParcelas ≈ valorGlobal`.
> Caso real: Itaporanga/PB — parcela 54.000, 2 parcelas, global 54.000. O mensal
> real é R$ 4.500. Sem o teste de coerência, o valor estoura 12×.

### 4. `numeroParcelas` não é confiável para mensalizar
Para achar o valor mensal, prefira `valorGlobal ÷ meses de vigência` (calculado das
datas) a `÷ numeroParcelas`, quando as parcelas parecerem erradas.

### 5. Os anexos NÃO são só PDF
O `/arquivos` entrega **PDF, RTF, DOC, DOCX, ZIP e até RAR** — e a extensão do nome
mente. **Detecte o formato pelos magic bytes** (`%PDF`, `{\rtf`, `PK\x03\x04`,
`\xD0\xCF\x11\xE0`). O leitor de referência já faz isso e tem extrator para cada um.

### 6. Muitos PDFs são digitalizados (imagem, sem texto)
`pdftotext` volta vazio. É preciso **OCR** (`pdftoppm` + `tesseract`). Detalhes que
importam:
- Rode OCR **página a página** e cacheie cada página (é lento; permite retomar).
- A tabela de itens (com QTD e preço) costuma estar na **página 3–6**, não na 1–2.
  OCR só das primeiras páginas perde o dado — leia até ~14 páginas.
- `OMP_THREAD_LIMIT=1` no ambiente do tesseract, senão os workers competem por CPU e
  a vazão despenca.
- 150 dpi entrega o mesmo texto que 300 dpi em ~25% menos tempo.

### 7. A coluna "quantidade" da tabela engana
Às vezes "QTD 24" são **meses**, não 24 unidades. "QTD 7.200" pode ser **horas**.
Alguns contratos precificam por **hora/diária/km** — nesses, o unitário não é
mensal. Confirme a unidade e o nº real de itens no texto do objeto.

### 8. Prova por aritmética (a técnica que funciona)
Para provar o valor unitário real, teste contra o valor global:
`quantidade × período × unitário = valor_global`. Se fecha exato, o unitário está
provado. Caso `n = 1`, isso é uma identidade trivial (não prova nada) — exija `n ≥ 2`
ou a quantidade declarada no texto.

### 9. Contratos "irmãos" da mesma ata
Várias secretarias puxam da mesma ata de registro de preço; aparecem contratos
distintos com o mesmo objeto e valor. Deduplique por `numero_controle_pncp` (são
contratos diferentes de fato), mas sinalize que vieram da mesma origem se precisar.

### 10. Educação com a API
Sem chave/autenticação, mas seja respeitoso: concorrência moderada (8–12 threads),
backoff em erro, **cache em disco** (o coletor de referência já cacheia por URL).
Trate 204/404 como "sem conteúdo", não como falha fatal.

## Para o produto de leads, o que importa de cada contrato

Mínimo para virar lead utilizável:
`numero_controle_pncp`, `objeto`, `valor_global`, `data_assinatura`,
`data_fim_vigencia`, `uf`, **CNPJ + razão social da empresa** (do detalhe), órgão
contratante, `pdf_url`, `url_portal`. O valor unitário e o nº de unidades são
**opcionais** — só valem a pena quando o perfil de captação exige (ex.: analisar
preço). Deixe `analisar_pdf` desligado por padrão para captação rápida; ligue quando
quiser o detalhe de preço.

## Verificação (sempre)

Confira totais contra a interface: `https://pncp.gov.br/app/contratos?q=<termo>`.
Os números têm que bater. Ao filtrar por data de assinatura, teste um caso conhecido.
