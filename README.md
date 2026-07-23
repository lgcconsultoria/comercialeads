# PNCP Lead Capture — Captador automático de leads B2G

Sistema que encontra empresas que **já têm contrato com o poder público** (via
[PNCP](https://pncp.gov.br)), organiza tudo num CRM e prepara o contato comercial.

## Para quem vai desenvolver (Claude Code)

**Comece lendo [`CLAUDE.md`](./CLAUDE.md).** Ele é a especificação mestra. Depois:

1. [`docs/01-visao-geral.md`](docs/01-visao-geral.md) — o problema e a tese de negócio
2. [`docs/02-arquitetura.md`](docs/02-arquitetura.md) — stack, estrutura de pastas, fluxo
3. [`docs/03-modelo-de-dados.md`](docs/03-modelo-de-dados.md) — tabelas e relações
4. [`docs/04-api-pncp-referencia.md`](docs/04-api-pncp-referencia.md) — **a parte mais valiosa**: como a API do PNCP funciona de verdade, com as armadilhas já mapeadas
5. [`docs/05-plano-de-build.md`](docs/05-plano-de-build.md) — milestones M1 a M7
6. [`docs/06-crm-e-outreach.md`](docs/06-crm-e-outreach.md) — funil e geração de contato
7. [`docs/07-notificacoes.md`](docs/07-notificacoes.md) — e-mail + WhatsApp
8. [`docs/08-lgpd-e-boas-praticas.md`](docs/08-lgpd-e-boas-praticas.md) — o que pode e o que não pode

## O que já vem pronto

`reference-code/` tem o coletor do PNCP **já testado contra a API real**, incluindo
o leitor de PDF/OCR que apura o valor unitário de cada contrato. Não reescreva do
zero — adapte para gravar no Supabase. Veja `reference-code/NOTAS.md`.

## Stack

Supabase (Postgres + Auth + Cron) · Python (coletor) · Next.js + Tailwind (CRM) ·
Resend/SMTP (e-mail) · Z-API/Twilio (WhatsApp).

## Setup rápido

```bash
cp .env.example .env      # preencha as chaves
# suba o schema no Supabase
psql "$SUPABASE_DB_URL" -f supabase/schema.sql
# rode o coletor
cd collector && pip install -r requirements.txt && python -m collector.run --perfil 4x4
```

## Status

- **M1 — Fundação de dados: construído.** Coletor em [`collector/`](./collector)
  portado do `reference-code/`, gravando via Supabase com upsert idempotente e
  emissão de `lead_eventos` na primeira aparição de cada contrato. Testes offline
  passando (`cd collector && pytest -q`). Falta o aceite contra um projeto Supabase
  real + PNCP ao vivo (roda no GitHub Actions). Ver [`PROGRESS.md`](./PROGRESS.md).
- **M2 — Busca:** base pronta no banco (`search_contratos` em
  `supabase/schema.sql`, com todos os filtros incl. intervalo de data de
  assinatura). Falta expor via API/RPC e o painel.
- **M3–M7:** a construir, seguindo os milestones do `CLAUDE.md`.
