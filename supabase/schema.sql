-- =====================================================================
-- PNCP Lead Capture — schema Supabase (Postgres)
-- Rode no SQL Editor do Supabase ou via `psql "$SUPABASE_DB_URL" -f schema.sql`
-- =====================================================================

create extension if not exists "uuid-ossp";
create extension if not exists unaccent;      -- busca sem acento
create extension if not exists pg_trgm;       -- busca aproximada

-- Config de full-text em português, ignorando acentos
do $$
begin
  if not exists (select 1 from pg_ts_config where cfgname = 'pt_unaccent') then
    create text search configuration pt_unaccent (copy = portuguese);
    alter text search configuration pt_unaccent
      alter mapping for hword, hword_part, word with unaccent, portuguese_stem;
  end if;
end$$;

-- =====================================================================
-- ÓRGÃOS PÚBLICOS (contratantes)
-- =====================================================================
create table if not exists orgaos (
  id            uuid primary key default uuid_generate_v4(),
  cnpj          text unique not null,
  razao_social  text,
  esfera        text,                 -- Federal / Estadual / Municipal
  poder         text,                 -- Executivo / Legislativo / Judiciário
  uf            text,
  municipio     text,
  criado_em     timestamptz default now()
);

-- =====================================================================
-- EMPRESAS CONTRATADAS  (os leads brutos)
-- =====================================================================
create table if not exists empresas (
  id                uuid primary key default uuid_generate_v4(),
  cnpj              text unique not null,
  razao_social      text,
  uf                text,
  municipio         text,
  -- enriquecimento posterior (Receita/Brasil API) — pode começar nulo:
  email             text,
  telefone          text,
  porte             text,
  cnae_principal    text,
  situacao_cadastral text,
  criado_em         timestamptz default now(),
  atualizado_em     timestamptz default now()
);

-- =====================================================================
-- CONTRATOS  (a esteira principal)
-- chave natural de deduplicação: numero_controle_pncp
-- =====================================================================
create table if not exists contratos (
  id                    uuid primary key default uuid_generate_v4(),
  numero_controle_pncp  text unique not null,       -- ex.: '07616162000106-2-000390/2025'
  orgao_id              uuid references orgaos(id),
  empresa_id            uuid references empresas(id),

  numero_contrato       text,
  objeto                text,
  modalidade            text,
  esfera                text,
  uf                    text,
  municipio             text,

  valor_global          numeric(16,2),
  valor_parcela         numeric(16,2),
  numero_parcelas       int,

  data_assinatura       date,          -- <<< filtro central pedido pelo usuário
  data_inicio_vigencia  date,
  data_fim_vigencia     date,

  -- resultado da leitura do PDF (opcional, quando o perfil pede análise):
  veiculos_apurados     int,
  valor_unitario_mensal numeric(16,2),
  fonte_valor           text,          -- 'PDF tabela' / 'reconciliação' / 'API' / etc.
  evidencia             text,          -- trecho do contrato que comprova
  pdf_url               text,
  url_portal            text,

  -- controle de coleta:
  primeira_vez          boolean default true,   -- virou lead_evento na 1a vez?
  cancelado             boolean default false,
  raw                   jsonb,                  -- payload cru da API, para auditoria
  visto_em              timestamptz default now(),
  atualizado_em         timestamptz default now(),

  -- coluna de busca full-text (gerada):
  busca                 tsvector generated always as (
                          to_tsvector('pt_unaccent',
                            coalesce(objeto,'') || ' ' || coalesce(numero_contrato,''))
                        ) stored
);

create index if not exists idx_contratos_busca      on contratos using gin (busca);
create index if not exists idx_contratos_assinatura on contratos (data_assinatura);
create index if not exists idx_contratos_valor      on contratos (valor_global);
create index if not exists idx_contratos_uf         on contratos (uf);
create index if not exists idx_contratos_empresa    on contratos (empresa_id);
create index if not exists idx_contratos_fimvig     on contratos (data_fim_vigencia);

-- itens do contrato/licitação
create table if not exists contrato_itens (
  id            uuid primary key default uuid_generate_v4(),
  contrato_id   uuid references contratos(id) on delete cascade,
  numero_item   int,
  descricao     text,
  unidade       text,
  quantidade    numeric(16,4),
  valor_unitario numeric(16,2),
  valor_total   numeric(16,2)
);

-- =====================================================================
-- PERFIS DE CAPTAÇÃO  (buscas recorrentes que rodam no cron diário)
-- =====================================================================
create table if not exists perfis_captacao (
  id            uuid primary key default uuid_generate_v4(),
  nome          text not null,
  termos        text[] not null,          -- {'locação de veículos','4x4'}
  uf            text[],                    -- {} = todas
  esfera        text[],
  valor_min     numeric(16,2),
  valor_max     numeric(16,2),
  objeto_regex  text,                      -- filtro fino opcional
  dias_janela   int default 30,            -- "últimos N dias" na coleta diária
  analisar_pdf  boolean default false,     -- baixa/le o PDF (mais lento)
  valor_alerta  numeric(16,2),             -- WhatsApp acima disso
  ativo         boolean default true,
  criado_em     timestamptz default now()
);

-- =====================================================================
-- LEADS  (um por empresa)  +  eventos e outreach
-- =====================================================================
create table if not exists leads (
  id            uuid primary key default uuid_generate_v4(),
  empresa_id    uuid unique references empresas(id),
  perfil_id     uuid references perfis_captacao(id),
  status        text default 'novo'
                check (status in ('novo','qualificado','contatado',
                                  'em_negociacao','ganho','perdido')),
  valor_total_contratado numeric(16,2) default 0,
  qtd_contratos int default 0,
  notas         text,
  criado_em     timestamptz default now(),
  atualizado_em timestamptz default now()
);

create table if not exists lead_eventos (
  id            uuid primary key default uuid_generate_v4(),
  lead_id       uuid references leads(id) on delete cascade,
  contrato_id   uuid references contratos(id),
  tipo          text not null,   -- 'novo_contrato' | 'nova_vitoria' | 'contato' | 'nota'
  descricao     text,
  criado_em     timestamptz default now()
);
create index if not exists idx_eventos_lead on lead_eventos (lead_id, criado_em desc);

create table if not exists outreach_drafts (
  id            uuid primary key default uuid_generate_v4(),
  lead_id       uuid references leads(id) on delete cascade,
  canal         text check (canal in ('email','whatsapp')),
  assunto       text,
  corpo         text,
  status        text default 'a_aprovar'
                check (status in ('a_aprovar','aprovado','enviado','descartado')),
  destinatario  text,
  criado_em     timestamptz default now(),
  enviado_em    timestamptz
);

-- =====================================================================
-- OBSERVABILIDADE da coleta
-- =====================================================================
create table if not exists coleta_execucoes (
  id                uuid primary key default uuid_generate_v4(),
  perfil_id         uuid references perfis_captacao(id),
  iniciado_em       timestamptz default now(),
  terminado_em      timestamptz,
  contratos_vistos  int default 0,
  contratos_novos   int default 0,
  erros             int default 0,
  detalhe           jsonb
);

-- =====================================================================
-- FUNÇÃO DE BUSCA  (usada pela API do painel — M2)
-- =====================================================================
create or replace function search_contratos(
  p_valor_min    numeric default null,
  p_valor_max    numeric default null,
  p_objeto       text    default null,
  p_uf           text    default null,
  p_esfera       text    default null,
  p_assinado_de  date    default null,
  p_assinado_ate date    default null,   -- ex.: '2025-02-28'
  p_so_vigentes  boolean default false,
  p_cnpj_empresa text    default null,
  p_limit        int     default 100,
  p_offset       int     default 0
) returns setof contratos
language sql stable as $$
  select c.*
  from contratos c
  left join empresas e on e.id = c.empresa_id
  where (p_valor_min    is null or c.valor_global   >= p_valor_min)
    and (p_valor_max    is null or c.valor_global   <= p_valor_max)
    and (p_uf           is null or c.uf              = p_uf)
    and (p_esfera       is null or c.esfera          = p_esfera)
    and (p_assinado_de  is null or c.data_assinatura >= p_assinado_de)
    and (p_assinado_ate is null or c.data_assinatura <= p_assinado_ate)
    and (p_cnpj_empresa is null or e.cnpj            = p_cnpj_empresa)
    and (not p_so_vigentes or c.data_fim_vigencia >= current_date)
    and (p_objeto is null or c.busca @@ plainto_tsquery('pt_unaccent', p_objeto))
    and not c.cancelado
  order by c.data_assinatura desc nulls last, c.valor_global desc
  limit p_limit offset p_offset;
$$;

-- =====================================================================
-- RLS  (habilite e ajuste conforme seu modelo de auth)
-- O coletor usa service_role (bypassa RLS). O browser usa a anon/authenticated.
-- =====================================================================
alter table orgaos            enable row level security;
alter table empresas          enable row level security;
alter table contratos         enable row level security;
alter table contrato_itens    enable row level security;
alter table perfis_captacao   enable row level security;
alter table leads             enable row level security;
alter table lead_eventos      enable row level security;
alter table outreach_drafts   enable row level security;
alter table coleta_execucoes  enable row level security;

-- Política simples: qualquer usuário autenticado lê e escreve.
-- (Refine para multiusuário/equipe conforme necessário.)
do $$
declare t text;
begin
  foreach t in array array['orgaos','empresas','contratos','contrato_itens',
      'perfis_captacao','leads','lead_eventos','outreach_drafts','coleta_execucoes']
  loop
    execute format(
      'create policy "auth_all_%1$s" on %1$s for all to authenticated using (true) with check (true);', t);
  end loop;
end$$;

-- =====================================================================
-- TRIGGERS utilitários
-- =====================================================================
create or replace function touch_atualizado_em() returns trigger
language plpgsql as $$
begin new.atualizado_em = now(); return new; end $$;

create trigger trg_contratos_touch before update on contratos
  for each row execute function touch_atualizado_em();
create trigger trg_empresas_touch before update on empresas
  for each row execute function touch_atualizado_em();
create trigger trg_leads_touch before update on leads
  for each row execute function touch_atualizado_em();
