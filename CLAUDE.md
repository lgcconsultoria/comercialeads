# CLAUDE.md — Instruções mestras para o Claude Code

> Leia este arquivo inteiro antes de escrever qualquer código. Ele é a fonte de
> verdade do projeto. Os detalhes de cada parte estão em `docs/`. O código Python
> em `reference-code/` **já funciona e foi validado contra a API real do PNCP** —
> use-o como base, não comece do zero.

---

## 1. O que estamos construindo (em uma frase)

Um **captador automático de leads B2G**: um sistema que varre diariamente os
contratos e licitações do poder público brasileiro (via PNCP), encontra empresas
que **já têm contrato com o governo**, salva tudo num banco de dados pesquisável,
e alimenta um CRM para que a gente entre em contato oferecendo serviços.

A tese comercial: *uma empresa que já venceu uma licitação e assinou contrato é um
lead qualificado* — ela existe, fatura, tem capacidade de habilitação e já opera no
setor público. Queremos falar com ela no momento certo (quando ganha algo novo).

## 2. Objetivos concretos (o que o usuário pediu, literalmente)

1. **Buscar contratos** do poder público com filtros: valor mínimo e máximo, objeto
   (palavras-chave), UF, e **data de assinatura** (ex.: "contratos assinados até
   02/2025" ou dentro de um período).
2. **Salvar num banco de dados** (Supabase) de forma estruturada e deduplicada.
3. **Rodar sozinho, todo dia**: uma varredura diária que detecta contratos novos e
   novas licitações vencidas.
4. **Avisar** quando uma empresa ganha uma licitação ou assina novo contrato
   (e-mail + WhatsApp).
5. **CRM**: cada empresa/contrato vira um lead. O CRM organiza o funil e **prepara
   rascunhos** de contato (e-mail e WhatsApp) para o usuário **aprovar e enviar**.

## 3. Decisões de arquitetura já tomadas (NÃO reabrir sem perguntar)

| Área | Decisão |
|---|---|
| Banco / Auth / Cron | **Supabase** (Postgres + Auth + Edge Functions + pg_cron) |
| Coletor de dados | **Python 3.11+** (o código de `reference-code/` já roda) |
| Painel web / CRM | **Next.js 14 (App Router) + TypeScript + Tailwind** |
| Hospedagem | Vercel (front) + Supabase (dados). Coletor: GitHub Actions **ou** Supabase Edge Function agendada |
| Alertas | **E-mail** (Resend ou SMTP) **+ WhatsApp** (via provedor plugável: Z-API ou Twilio) |
| Outreach | Sistema **gera rascunho** → usuário **aprova** → envia. NUNCA envio 100% automático |
| Busca | **Genérica por filtro** + "perfis de captação" salvos que rodam diariamente |
| Fonte primária | **PNCP** (Portal Nacional de Contratações Públicas) — API pública oficial |

## 4. Ordem de construção (milestones)

Construa e **valide cada milestone antes de ir para o próximo**. Não pule para o
front-end antes do coletor gravar dados reais.

- **M1 — Fundação de dados.** Suba o schema do Supabase (`supabase/schema.sql`).
  Adapte o coletor Python de `reference-code/` para gravar em `orgaos`, `empresas`,
  `contratos` e `contrato_itens` em vez de JSON/XLSX. Deduplicação por
  `numero_controle_pncp`. **Critério de aceite:** rodar o coletor com um filtro e
  ver linhas reais no Supabase.

- **M2 — Busca e filtros.** API interna (Next.js route handlers ou Supabase RPC)
  que filtra contratos por valor mín/máx, objeto (full-text PT-BR), UF, esfera e
  **intervalo de data de assinatura**. **Critério:** `GET /api/contratos?valor_min=...&data_ate=2025-02-28` retorna o esperado.

- **M3 — Painel web.** Tela de busca com os filtros acima, tabela de resultados,
  link para o PDF do contrato e para a página do PNCP. Exportar CSV/XLSX.

- **M4 — Coleta diária automática.** Agende o coletor (GitHub Actions cron ou
  pg_cron chamando Edge Function). A cada rodada, marque contratos **novos** (não
  vistos antes) e gere eventos de lead. **Critério:** rodar dois dias seguidos e só
  os realmente novos viram evento.

- **M5 — CRM.** Cada empresa vira `lead`. Funil (`novo → qualificado → contatado →
  em_negociacao → ganho/perdido`). Timeline de eventos por empresa (todo contrato
  que ela assina aparece ali).

- **M6 — Alertas + outreach.** Digest diário por e-mail. Alerta WhatsApp para leads
  acima de um valor configurável. Gerador de rascunho de e-mail/mensagem
  personalizado por lead, salvo como `outreach_draft` com status `a_aprovar`.

- **M7 — Perfis de captação.** O usuário salva buscas recorrentes (ex.: "4x4",
  "obras > 1M em SC", "TI no RS"). Cada perfil roda no cron diário e alimenta o
  funil separadamente.

Detalhamento de cada milestone em `docs/05-plano-de-build.md`.

## 5. O que já está resolvido para você (não reinvente)

O coletor do PNCP foi construído e **auditado** neste projeto antes de você chegar.
`reference-code/` contém a lógica que funciona. Os pontos críticos — que custaram
muito para acertar — estão em `docs/04-api-pncp-referencia.md`. **Leia esse doc.**
Resumo do que você herda pronto:

- Como paginar a busca do PNCP por múltiplos termos e deduplicar.
- Como descer de um contrato para a compra/licitação, os itens e o PDF.
- **As armadilhas**: valor unitário que na verdade é o lote inteiro; `valorParcela`
  incoerente; anexos que não são PDF (RTF/DOC/ZIP/RAR); PDFs digitalizados que
  exigem OCR; a API **não diz quantos veículos/unidades** o contrato cobre — isso
  só sai lendo o PDF.
- O parser que lê o PDF e prova o valor unitário pela aritmética
  (`quantidade × período × unitário = valor global`).

## 6. Regras invioláveis

1. **Só fontes oficiais e públicas.** PNCP é dado aberto. Não burlar bloqueios, não
   usar fonte não autorizada. Respeitar `robots.txt` e limites de taxa da API.
2. **Nada de envio automático de mensagem.** Todo contato passa por aprovação
   humana. Ver `docs/08-lgpd-e-boas-praticas.md`.
3. **LGPD.** Dados de contrato são públicos, mas o uso para prospecção tem regras.
   Todo e-mail de outreach precisa de opt-out. Não capturar dado pessoal sensível.
4. **Segredos fora do git.** Tudo em `.env` (veja `.env.example`). Nunca commitar
   chave de API, service_role do Supabase, token de WhatsApp.
5. **Idempotência.** O coletor roda todo dia; rodar duas vezes o mesmo dia não pode
   duplicar contrato nem disparar alerta repetido. Chave natural:
   `numero_controle_pncp`.
6. **Cache e educação com a API.** Reaproveitar o cache em disco do coletor.
   Concorrência limitada. Backoff em erro.

## 7. Como validar que está funcionando

- Coletor: rodar com um filtro conhecido e conferir contra a página do PNCP
  (`https://pncp.gov.br/app/contratos`). Os números têm que bater.
- Datas: testar explicitamente "assinados até 2025-02-28" e um período fechado.
- Dedup: rodar o coletor 2x seguidas → zero linhas novas na segunda.
- Alertas: simular um contrato novo → um (e só um) evento e um rascunho gerado.

## 8. Stack de comandos esperada

```bash
# coletor
cd collector && pip install -r requirements.txt && python -m collector.run --perfil 4x4

# web
cd web && npm install && npm run dev

# supabase (local, opcional)
supabase start && supabase db push
```

Estruture o repo como em `docs/02-arquitetura.md`. Comece pelo M1.
