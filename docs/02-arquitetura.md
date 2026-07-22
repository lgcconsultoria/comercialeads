# 02 — Arquitetura

## Visão em camadas

```
┌─────────────────────────────────────────────────────────────┐
│  FONTE          PNCP API pública (pncp.gov.br)               │
└───────────────┬─────────────────────────────────────────────┘
                │  coleta diária (cron)
┌───────────────▼─────────────────────────────────────────────┐
│  COLETOR (Python)                                            │
│   • busca multi-termo + paginação + dedup                   │
│   • enriquecimento: contrato → compra → itens → PDF         │
│   • leitor de PDF/OCR (apura valor unitário)                │
│   • grava no Supabase (upsert idempotente)                  │
└───────────────┬─────────────────────────────────────────────┘
                │  SQL / REST
┌───────────────▼─────────────────────────────────────────────┐
│  SUPABASE  (Postgres + Auth + Storage + pg_cron)            │
│   tabelas: orgaos, empresas, contratos, contrato_itens,     │
│            perfis_captacao, leads, lead_eventos,            │
│            outreach_drafts, coleta_execucoes                │
│   full-text search PT-BR · RLS · views de funil            │
└───────────────┬───────────────────────────┬─────────────────┘
                │ REST/RPC                   │ triggers/eventos
┌───────────────▼─────────────┐   ┌──────────▼──────────────────┐
│  WEB / CRM (Next.js)        │   │  NOTIFICADOR                │
│   • busca com filtros       │   │   • digest diário e-mail    │
│   • tabela + export         │   │   • alerta WhatsApp         │
│   • funil kanban            │   │   • gera outreach_draft     │
│   • aprovar/enviar outreach │   │     (status a_aprovar)      │
└─────────────────────────────┘   └─────────────────────────────┘
```

## Estrutura de pastas do repositório

```
pncp-lead-capture/
├── CLAUDE.md
├── README.md
├── .env.example
├── .gitignore
│
├── collector/                    # coletor Python (M1, M4)
│   ├── requirements.txt
│   ├── collector/
│   │   ├── __init__.py
│   │   ├── config.py             # lê .env
│   │   ├── pncp_client.py        # <- baseado em reference-code/pncp_busca.py
│   │   ├── pdf_reader.py         # <- baseado em reference-code/pncp_pdf.py
│   │   ├── enrich.py             # contrato → compra → itens → PDF
│   │   ├── db.py                 # cliente Supabase (upsert idempotente)
│   │   ├── dedup.py
│   │   └── run.py                # ponto de entrada: --perfil / --filtro
│   └── tests/
│
├── web/                          # Next.js 14 + TS + Tailwind (M3, M5, M6)
│   ├── package.json
│   ├── app/
│   │   ├── (dashboard)/
│   │   │   ├── contratos/        # busca com filtros (M2/M3)
│   │   │   ├── leads/            # funil / CRM (M5)
│   │   │   └── perfis/           # perfis de captação (M7)
│   │   └── api/
│   │       ├── contratos/route.ts
│   │       ├── leads/route.ts
│   │       └── outreach/route.ts
│   ├── lib/supabase.ts
│   └── components/
│
├── supabase/
│   ├── schema.sql                # tabelas + RLS + índices + full-text
│   ├── seed.sql                  # perfis exemplo (inclui "4x4")
│   └── functions/                # Edge Functions (cron, notificador)
│       ├── coleta-diaria/
│       └── notificador/
│
├── docs/                         # esta pasta
└── reference-code/               # código já validado (ponto de partida)
```

## Fluxo de uma rodada diária

1. **pg_cron** (ou GitHub Actions) dispara `coleta-diaria` uma vez ao dia.
2. Para cada **perfil de captação** ativo, o coletor roda a busca (termos + filtros).
3. Para cada contrato encontrado, faz upsert em `contratos` por
   `numero_controle_pncp`. Se é a primeira vez que se vê aquele contrato →
   marca `primeira_vez = true` e cria um registro em `lead_eventos`.
4. Enriquecimento: baixa itens e (quando o perfil pede) o PDF, apura valor unitário.
5. `empresas` recebe upsert por CNPJ; o contrato aponta para a empresa.
6. Cada empresa nova ou com contrato novo vira/atualiza um `lead`.
7. O **notificador** varre os `lead_eventos` do dia, monta o digest, dispara e-mail
   e (para leads acima do limite) WhatsApp, e gera `outreach_drafts` com status
   `a_aprovar`.

## Onde roda o coletor?

Duas opções — escolha uma e documente no README:

- **GitHub Actions (recomendado para começar):** um workflow com `schedule: cron`
  roda o coletor Python, que fala com o Supabase via REST/service_role. Simples,
  grátis, logs no próprio GitHub.
- **Supabase Edge Function + pg_cron:** o coletor vira função agendada. Mais
  integrado, mas Edge Functions são Deno/TS — exigiria reescrever o coletor ou
  chamar um serviço Python externo. Só faça isso se quiser tudo dentro do Supabase.

## Autenticação

- Painel web protegido por **Supabase Auth** (e-mail/senha ou magic link). Só o
  usuário e a equipe acessam.
- **RLS** ligado em todas as tabelas. O coletor usa a `service_role` (bypassa RLS)
  apenas no backend, nunca exposta ao browser.

## Princípios de engenharia

- **Idempotência acima de tudo.** Chave natural `numero_controle_pncp` em contratos,
  CNPJ em empresas. Upsert, nunca insert cego.
- **Cache de rede.** Reaproveite o cache em disco do coletor de referência.
- **Falha isolada.** Um PDF ilegível não pode derrubar a rodada. Registre e siga.
- **Observabilidade.** Tabela `coleta_execucoes` guarda início, fim, nº de contratos
  vistos/novos, erros. O painel mostra a saúde da última coleta.
