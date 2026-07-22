# PROGRESS — acompanhamento do build

Marque conforme concluir. Cada milestone tem critério de aceite em
`docs/05-plano-de-build.md`.

- [ ] **M1** — Schema no Supabase + coletor grava contratos reais (dedup ok)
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
-
