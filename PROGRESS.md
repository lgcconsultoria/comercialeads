# PROGRESS — acompanhamento do build

Marque conforme concluir. Cada milestone tem critério de aceite em
`docs/05-plano-de-build.md`.

- [x] **M1** — Coletor `collector/` portado do `reference-code/` e gravando via
  Supabase (upsert idempotente por `numero_controle_pncp`/CNPJ + `lead_eventos` na
  1ª aparição). Schema em `supabase/schema.sql`. **Falta rodar contra um projeto
  Supabase real** (credenciais) e a **página de aceite contra o PNCP** — a coleta
  ao vivo precisa de rede aberta (roda no GitHub Actions; ver nota abaixo).
- [ ] **M2** — API de busca com todos os filtros (inclui data de assinatura)
- [ ] **M3** — Painel web de busca + export
- [ ] **M4** — Coleta diária agendada + detecção de novidade + eventos
- [ ] **M5** — CRM / funil com timeline por empresa
- [ ] **M6** — Digest e-mail + alerta WhatsApp + gerador de outreach (a_aprovar)
- [ ] **M7** — Perfis de captação rodando no cron

## Decisões travadas (do CLAUDE.md)
- Stack: Supabase + Next.js + Python
- Alertas: e-mail + WhatsApp (WhatsApp plugável)
- Outreach: rascunho → aprovação humana → envio (nunca automático)
- Busca: genérica por filtro + perfis salvos

## Notas de implementação (preencha ao longo do caminho)

### M1 — coletor (feito)
- Pacote `collector/collector/`: `config` (lê .env), `http` (cache em disco,
  ciente de proxy, backoff), `pncp_client` (busca multi-termo + paginação + dedup
  por perfil), `enrich` (contrato → detalhe → **CNPJ/razão do fornecedor** → compra
  → itens → PDF), `pdf_reader` (magic bytes, OCR página a página com
  `OMP_THREAD_LIMIT=1`, **prova aritmética** do valor unitário), `db` (upsert
  idempotente + `leads`/`lead_eventos`/`coleta_execucoes`), `dedup` (filtros baratos
  por perfil), `run` (`--perfil` / `--todos-perfis` / `--filtro`).
- **Generalização** (conforme `reference-code/NOTAS.md`): termos/filtros vêm de
  `perfis_captacao`, não de constantes; saída em Supabase, não JSON; `analisar_pdf`
  ligado por perfil.
- **Testes** offline em `collector/tests/` (15 casos, todos passando): parsing do
  controle, moeda BR, dedup/filtragem por perfil, e a prova aritmética que rejeita
  "unitário = lote" e a identidade trivial `n=1`. Rode: `cd collector && pytest -q`.
- **Pendências de aceite** (precisam de ambiente com credenciais e rede aberta):
  1. subir `supabase/schema.sql` num projeto Supabase e preencher `SUPABASE_URL` +
     `SUPABASE_SERVICE_ROLE`;
  2. rodar o coletor e conferir as linhas contra `https://pncp.gov.br/app/contratos`;
  3. rodar 2× seguidas → zero duplicatas na 2ª.
  Neste ambiente de build o host `pncp.gov.br` está fora da allowlist de rede
  (proxy 403), então a coleta ao vivo roda no **GitHub Actions** (workflow em
  `.github/workflows/coleta-diaria.yml`).

### Próximo
- **M2** já tem a base no banco: a função `search_contratos(...)` está em
  `supabase/schema.sql` (todos os filtros, inclusive intervalo de data de
  assinatura). Falta expor via API do Next.js / RPC e o painel (M3).
