# 05 — Plano de build (milestones)

Construa em ordem. Cada milestone tem um **critério de aceite** — não avance sem
cumprir. Marque o progresso num arquivo `PROGRESS.md` na raiz.

---

## M1 — Fundação de dados

**Objetivo:** o coletor grava contratos reais no Supabase.

- Suba `supabase/schema.sql` no projeto Supabase.
- Porte o coletor de `reference-code/` para o pacote `collector/`:
  - `pncp_client.py` = busca + paginação + dedup (de `pncp_busca.py`).
  - `pdf_reader.py` = leitura de PDF/OCR (de `pncp_pdf.py`).
  - `db.py` = upsert em `orgaos`, `empresas`, `contratos`, `contrato_itens`.
- Deduplicação por `numero_controle_pncp` (contratos) e CNPJ (empresas).
- `run.py --filtro '{"termos":["locação de veículos"],"uf":"SC"}'`.

**Aceite:** rodar o coletor e ver linhas reais no Supabase; rodar 2x → nenhuma
duplicata na segunda vez.

---

## M2 — Busca e filtros (API)

**Objetivo:** consultar contratos por todos os filtros que o usuário pediu.

Filtros obrigatórios (combináveis):
- `valor_min`, `valor_max` (sobre `valor_global`);
- `objeto` (full-text PT-BR sobre `objeto` + descrição de itens);
- `uf`, `esfera`, `modalidade`;
- **`data_assinatura_de`, `data_assinatura_ate`** (o requisito central: "assinados
  até 02/2025", ou período);
- `vigente` (só contratos com `data_fim_vigencia >= hoje`);
- `cnpj_empresa` (todos os contratos de uma empresa).

Implemente como Supabase RPC (`search_contratos(...)`) **ou** route handler
`GET /api/contratos`. Paginação e ordenação (por valor, por data).

**Aceite:**
```
GET /api/contratos?valor_min=200000&data_assinatura_ate=2025-02-28&objeto=locação%20de%20veículos&uf=SC
```
retorna os contratos certos, e os totais batem com a página do PNCP.

---

## M3 — Painel web de busca

**Objetivo:** a pessoa usa os filtros pela tela.

- Formulário com todos os filtros do M2 (inputs de valor, date range picker para
  assinatura, campo de objeto, selects de UF/esfera).
- Tabela de resultados: órgão, empresa, objeto, valor, data de assinatura, vigência,
  link para o **PDF do contrato** e para a **página no PNCP**.
- Botão **Exportar** (CSV e XLSX).
- Botão **"Salvar como perfil de captação"** (leva ao M7).

**Aceite:** buscar "assinados entre 01/2025 e 03/2025, valor > 100k, objeto obras" e
exportar a planilha.

---

## M4 — Coleta diária automática

**Objetivo:** o sistema se alimenta sozinho.

- Agende o coletor: GitHub Actions `schedule` (cron diário) **ou** pg_cron chamando
  Edge Function. Documente qual escolheu.
- A cada rodada: para cada perfil ativo, rodar a busca; upsert; **detectar
  novidade** (contrato cujo `numero_controle_pncp` nunca foi visto) e gravar
  `lead_eventos(tipo='novo_contrato')`.
- Também detectar **nova licitação vencida** por uma empresa já conhecida
  (`lead_eventos(tipo='nova_vitoria')`).
- Gravar métricas em `coleta_execucoes`.

**Aceite:** rodar dois dias seguidos (pode simular mudando a data); só os realmente
novos geram evento; `coleta_execucoes` mostra a contagem.

---

## M5 — CRM (funil)

**Objetivo:** cada empresa é um lead gerenciável.

- `leads`: um por empresa (CNPJ). Status: `novo → qualificado → contatado →
  em_negociacao → ganho → perdido`.
- Tela kanban por status + tela de detalhe do lead com:
  - dados da empresa (CNPJ, razão social, UF, contato se enriquecido);
  - **timeline** de todos os contratos/eventos daquela empresa;
  - valor total já contratado com o poder público (soma dos contratos);
  - campo de anotações e histórico de outreach.
- Mover lead entre colunas (drag & drop ou select).

**Aceite:** um lead com 3 contratos mostra os 3 na timeline e o valor somado.

---

## M6 — Alertas + outreach

**Objetivo:** ser avisado e ter o contato pronto para aprovar.

- **Digest diário por e-mail:** resumo dos `lead_eventos` do dia (novos contratos,
  novas vitórias), agrupado por perfil de captação, com link para cada lead.
- **Alerta WhatsApp:** para leads acima de um `valor_alerta` configurável, mensagem
  curta com CNPJ, objeto, valor e link para o CRM. Provedor plugável (Z-API/Twilio).
- **Gerador de outreach:** para um lead, gerar rascunho de e-mail e de mensagem de
  WhatsApp personalizados (nome da empresa, o que ela ganhou, proposta de valor).
  Salvar em `outreach_drafts` com status `a_aprovar`.
- **Aprovar e enviar:** na tela do lead, o usuário edita o rascunho, aprova e envia.
  Só nesse clique o e-mail/WhatsApp sai. Registrar o envio na timeline.

**Aceite:** um contrato novo acima do limite gera 1 evento, 1 linha no digest, 1
alerta WhatsApp e 1 rascunho `a_aprovar`; aprovar dispara o envio e registra.

---

## M7 — Perfis de captação

**Objetivo:** buscas recorrentes que rodam sozinhas.

- `perfis_captacao`: nome, termos de busca, filtros (valor, UF, objeto, período
  relativo tipo "últimos 30 dias"), `valor_alerta`, ativo/inativo.
- O cron diário roda **cada perfil ativo** e alimenta o funil marcando de qual
  perfil veio o lead.
- Tela de gestão de perfis (criar, editar, ativar/pausar). Seed traz um perfil
  "Locação de veículos 4x4" pronto como exemplo (ver `supabase/seed.sql`).

**Aceite:** criar um perfil "Obras > 1M em SC", ativar, rodar o cron, ver leads
daquele perfil aparecerem marcados.

---

## Ordem de prioridade se o tempo apertar

M1 → M2 → M4 → M6 são o coração (captura + alerta). M3 (tela de busca), M5 (funil
visual) e M7 (perfis) são a camada de produto. Um MVP mínimo funcional é
**M1+M2+M4+M6 com digest por e-mail** — já capta e avisa. WhatsApp, kanban e perfis
vêm em seguida.
