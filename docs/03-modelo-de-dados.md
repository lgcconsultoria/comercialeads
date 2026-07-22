# 03 — Modelo de dados

O schema completo e executável está em [`supabase/schema.sql`](../supabase/schema.sql).
Este doc explica o "porquê" de cada tabela.

## Diagrama de relações

```
orgaos ──1:N──┐
              ├──> contratos ──1:N──> contrato_itens
empresas ─1:N─┘        │
    │                  └──> lead_eventos ──N:1──> leads
    └──1:1──> leads ──1:N──> outreach_drafts
perfis_captacao ──1:N──> leads
perfis_captacao ──1:N──> coleta_execucoes
```

## Tabelas

**`orgaos`** — o contratante (prefeitura, autarquia, tribunal...). Chave: CNPJ.

**`empresas`** — a contratada. **É o lead bruto.** Chave: CNPJ. Campos de contato
(`email`, `telefone`, `cnae`, `porte`) começam nulos e são preenchidos por
enriquecimento posterior (ver abaixo).

**`contratos`** — a esteira principal. Chave natural de deduplicação:
`numero_controle_pncp` (único). É o que garante idempotência da coleta diária.
Guarda `data_assinatura` (o filtro central do usuário), valores, vigência, e os
campos de análise de PDF (opcionais). `raw` guarda o JSON cru da API para auditoria.
A coluna `busca` é um `tsvector` gerado para full-text em português sem acento.

**`contrato_itens`** — itens da licitação/contrato (descrição, qtd, unitário).

**`perfis_captacao`** — buscas recorrentes que o cron roda todo dia. Cada perfil tem
termos, filtros, janela de dias, se deve analisar PDF e o valor a partir do qual
dispara alerta de WhatsApp.

**`leads`** — um por empresa. Status do funil, valor total já contratado, nº de
contratos. Aponta para o perfil que o capturou.

**`lead_eventos`** — timeline. Cada `novo_contrato`/`nova_vitoria`/`contato`/`nota`
vira uma linha. É o que alimenta o digest diário e a tela do lead.

**`outreach_drafts`** — rascunhos de e-mail/WhatsApp gerados pelo sistema. Status
`a_aprovar → aprovado → enviado`. **Nada sai sem passar por `aprovado`.**

**`coleta_execucoes`** — log de cada rodada do coletor (quantos vistos, quantos
novos, erros). Base da tela de "saúde da coleta".

## Enriquecimento de empresa (contato)

O PNCP dá CNPJ e razão social, mas **não dá e-mail/telefone** da empresa. Para o
outreach funcionar, enriqueça `empresas` a partir do CNPJ usando uma fonte pública:

- **BrasilAPI** (`https://brasilapi.com.br/api/cnpj/v1/{cnpj}`) — grátis, traz
  situação cadastral, CNAE, porte, e às vezes e-mail/telefone declarados.
- **ReceitaWS** / **CNPJá** — alternativas (algumas com limite/pago).

Faça o enriquecimento **sob demanda** (quando o lead entra no funil) para não
estourar limite de taxa. Guarde `situacao_cadastral` — não faz sentido prospectar
empresa baixada/inapta.

## Deduplicação e idempotência

- **contratos**: `upsert ... on conflict (numero_controle_pncp)`. Na primeira vez que
  um contrato aparece, `primeira_vez = true` e gera `lead_eventos`. Nas rodadas
  seguintes, só atualiza (`atualizado_em`), não gera evento novo.
- **empresas**: `upsert ... on conflict (cnpj)`.
- **leads**: um por `empresa_id` (único). Recalcule `valor_total_contratado` e
  `qtd_contratos` a cada contrato novo daquela empresa.

## Consultas típicas (já cobertas pela função `search_contratos`)

```sql
-- Contratos assinados até 02/2025, valor > 200k, objeto "locação de veículos", SC
select * from search_contratos(
  p_valor_min => 200000,
  p_objeto    => 'locação de veículos',
  p_uf        => 'SC',
  p_assinado_ate => '2025-02-28'
);

-- Todos os contratos de uma empresa (para a timeline do lead)
select * from search_contratos(p_cnpj_empresa => '12345678000199');

-- Leads do funil por status
select l.*, e.razao_social, e.uf
from leads l join empresas e on e.id = l.empresa_id
where l.status = 'novo' order by l.valor_total_contratado desc;
```
