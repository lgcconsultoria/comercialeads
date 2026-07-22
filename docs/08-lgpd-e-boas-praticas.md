# 08 — LGPD, ética e boas práticas

> Não é aconselhamento jurídico. É um guia de bom senso para o sistema nascer
> defensável. Para decisões sensíveis, consulte um advogado.

## O que é permitido

- **Dados de contrato são públicos.** O PNCP é transparência ativa obrigatória
  (Lei 14.133/2021 + LAI). Coletar, armazenar e analisar contratos públicos é
  legítimo.
- **CNPJ e razão social** são dados de pessoa jurídica — a LGPD protege
  principalmente pessoa **física**. Prospecção B2B a partir de dado público de
  empresa tem base legal mais confortável (legítimo interesse).

## Onde está o risco

- **Dado pessoal misturado.** Sócio, representante, e-mail/telefone que sejam de
  pessoa física identificável entram na LGPD. Trate com cuidado: colete só o
  necessário para o contato comercial, não guarde dado sensível.
- **E-mail marketing / cold outreach.** Enviar e-mail comercial não solicitado tem
  regras (LGPD art. 7º, legítimo interesse; e boas práticas anti-spam). Mitigue:
  - **opt-out claro em todo e-mail** (rodapé "responda 'sair' para não receber");
  - honre o descadastro imediatamente e para sempre;
  - não compre nem revenda listas; use só o que você coletou de fonte pública;
  - não dispare volume que caracterize spam.
- **WhatsApp ativo.** Iniciar conversa com quem não é seu contato é área cinzenta e
  pode gerar bloqueio/denúncia. Por isso: **alerta de WhatsApp vai para a equipe**, e
  o contato com o lead por WhatsApp passa por aprovação humana (doc 06/07).

## Regras que o sistema DEVE cumprir (implemente)

1. **Aprovação humana antes de qualquer envio.** Nenhum e-mail/WhatsApp sai sem um
   humano clicar "aprovar". (Já é a arquitetura escolhida.)
2. **Opt-out funcional.** Uma flag `descadastrado` na empresa; quem pediu para sair
   nunca mais recebe rascunho nem envio.
3. **Registro de base legal e finalidade.** Guarde de onde veio o dado (PNCP, data
   da coleta) — `contratos.raw` e `visto_em` já servem de trilha.
4. **Minimização.** Só enriqueça contato quando o lead entra no funil, não em massa.
   Não guarde dado que você não vai usar.
5. **Situação cadastral.** Não prospecte empresa baixada/inapta (checar na
   BrasilAPI).
6. **Rate limit e robots.** Seja educado com a API pública; não a sobrecarregue.
7. **Segurança.** RLS ligado, service_role só no backend, segredos em `.env`, HTTPS.

## Postura recomendada de outreach

- Personalizado e relevante (referencie o contrato específico), não disparo em massa.
- Baixo volume, alta qualidade. Isso protege sua reputação de remetente e sua marca.
- Tom de parceria, não de venda agressiva.
- Sempre com saída fácil para o destinatário.

Seguindo isso, o sistema opera dentro do legítimo interesse comercial B2B e minimiza
risco de LGPD e de bloqueio de e-mail/WhatsApp.
