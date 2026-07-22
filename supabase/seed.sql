-- Perfis de captação de exemplo. Ajuste/adicione os seus.

insert into perfis_captacao (nome, termos, uf, valor_min, valor_max, dias_janela, analisar_pdf, valor_alerta, ativo)
values
  ('Locação de veículos 4x4',
   array['locação de veículos','camionete 4x4','pick-up 4x4','locação de veículos sem motorista'],
   null, 100000, null, 30, true, 200000, true),

  ('Obras acima de 1M em SC',
   array['obra','construção','reforma','pavimentação','engenharia'],
   array['SC'], 1000000, null, 30, false, 1000000, true),

  ('Serviços de TI',
   array['software','sistema','licença de software','desenvolvimento de sistema','TI'],
   null, 50000, null, 30, false, 300000, false)
on conflict do nothing;
