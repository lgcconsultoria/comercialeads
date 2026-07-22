# collector — coletor PNCP → Supabase (M1)

Porta o motor validado de [`../reference-code/`](../reference-code) para um pacote
genérico, parametrizado por **perfis de captação**, que grava contratos de forma
idempotente no Supabase. Leia primeiro [`../CLAUDE.md`](../CLAUDE.md) e
[`../docs/04-api-pncp-referencia.md`](../docs/04-api-pncp-referencia.md).

## Estrutura

```
collector/collector/
├── config.py        # lê .env (Supabase, cache, workers)
├── http.py          # GET com cache em disco, backoff, ciente de proxy
├── pncp_client.py   # busca multi-termo + paginação + dedup por perfil
├── enrich.py        # contrato → detalhe (CNPJ fornecedor) → compra → itens → PDF
├── pdf_reader.py    # magic bytes + OCR + prova aritmética do valor unitário
├── db.py            # upsert idempotente + leads/lead_eventos/coleta_execucoes
├── dedup.py         # filtros baratos por perfil (UF, valor, janela, regex)
├── textutil.py      # norm / moeda BR
└── run.py           # CLI: --perfil | --todos-perfis | --filtro
```

## Setup

```bash
# 1. dependências Python
pip install -r requirements.txt

# 2. binários de sistema para o leitor de PDF (só se for usar analisar_pdf)
sudo apt-get install -y poppler-utils tesseract-ocr tesseract-ocr-por libreoffice

# 3. variáveis de ambiente (copie ../.env.example para ../.env e preencha)
export SUPABASE_URL=...            # https://xxxx.supabase.co
export SUPABASE_SERVICE_ROLE=...   # SÓ no backend, nunca no browser

# 4. suba o schema no Supabase (uma vez)
psql "$SUPABASE_DB_URL" -f ../supabase/schema.sql
psql "$SUPABASE_DB_URL" -f ../supabase/seed.sql   # perfis de exemplo
```

## Uso

```bash
# um perfil salvo (pelo nome exato em perfis_captacao)
python -m collector.run --perfil "Locação de veículos 4x4"

# todos os perfis ativos (o que o cron diário roda)
python -m collector.run --todos-perfis

# filtro ad-hoc, sem perfil salvo
python -m collector.run --filtro '{"termos":["locação de veículos"],"uf":["SC"],"valor_min":200000}'
```

## Testes

Testes offline (sem rede, sem Supabase) das funções puras — incluindo a prova
aritmética que rejeita "unitário = lote inteiro" e a identidade trivial `n=1`:

```bash
python -m pytest -q
```

## Critério de aceite do M1

1. Rodar o coletor com um filtro e ver **linhas reais** em `contratos`/`empresas`.
2. Conferir os totais contra `https://pncp.gov.br/app/contratos?q=<termo>`.
3. Rodar **2× seguidas** → nenhuma duplicata na segunda (idempotência por
   `numero_controle_pncp`), e só a primeira aparição gera `lead_eventos`.

## Idempotência (por quê funciona)

- Cache HTTP por URL em disco (`PNCP_CACHE`) — rodar de novo não rebate a API.
- `upsert ... on conflict (numero_controle_pncp)` em contratos, `(cnpj)` em
  órgãos/empresas.
- `primeira_vez` só é `true` na inserção; `lead_eventos` só é emitido nessa vez.
