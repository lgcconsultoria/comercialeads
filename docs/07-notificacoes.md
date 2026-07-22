# 07 — Notificações (e-mail + WhatsApp)

O notificador roda ao final de cada coleta diária. Ele varre os `lead_eventos` do
dia e dispara os avisos.

## Digest diário por e-mail

- **Quando:** uma vez ao dia, após a coleta.
- **Para quem:** o(s) e-mail(s) da equipe (config em `.env`: `DIGEST_TO`).
- **Conteúdo:** eventos do dia agrupados por perfil de captação. Para cada:
  empresa, objeto, valor, órgão, UF, data de assinatura, link para o lead no CRM e
  link para o PDF/PNCP.
- **Provedor:** [Resend](https://resend.com) (simples, tem free tier) ou SMTP
  genérico. Deixe atrás de uma interface `EmailProvider` para trocar fácil.

```
EMAIL_PROVIDER=resend            # resend | smtp
RESEND_API_KEY=...
DIGEST_FROM="Leads B2G <leads@seudominio.com>"
DIGEST_TO=voce@seudominio.com
```

## Alerta de WhatsApp (leads quentes)

- **Quando:** assim que entra um lead cujo contrato passa do `valor_alerta` do
  perfil.
- **Conteúdo:** mensagem curta — empresa, objeto resumido, valor, link do CRM.
- **Provedor plugável.** WhatsApp exige API de terceiro; **isto o usuário contrata
  depois**. Deixe a integração atrás de uma interface `WhatsAppProvider` com duas
  implementações possíveis:
  - **Z-API** (`z-api.io`) — popular no Brasil, conecta a um número via QR, barato.
  - **Twilio WhatsApp** / **Meta Cloud API** — oficial, exige aprovação de template
    de mensagem (HSM) e número comercial.

```
WHATSAPP_PROVIDER=zapi           # zapi | twilio | meta | disabled
ZAPI_INSTANCE=...
ZAPI_TOKEN=...
ALERT_WHATSAPP_TO=+5548999999999
```

> **Importante sobre WhatsApp:** enviar mensagem ativa (você inicia a conversa) para
> quem não é seu contato exige, na API oficial da Meta, um **template pré-aprovado**
> e o número precisa ser comercial. A Z-API contorna isso usando um número comum,
> mas com risco de bloqueio se houver denúncia de spam. **Por isso o alerta de
> WhatsApp deve ir para VOCÊ (equipe), não para o lead.** O contato com o lead por
> WhatsApp é feito via rascunho aprovado (doc 06), com moderação humana.

## Idempotência dos alertas

Nunca alertar duas vezes o mesmo evento. Marque o `lead_evento` como notificado
(coluna extra `notificado_em` ou uma tabela `notificacoes`). Se a coleta rodar de
novo no mesmo dia, o digest não repete o que já foi enviado.

## Interfaces sugeridas (para trocar provedor sem reescrever)

```ts
interface EmailProvider   { send(to: string[], subject: string, html: string): Promise<void> }
interface WhatsAppProvider { send(to: string, text: string): Promise<void> }
```

Implemente `ResendEmail`, `SmtpEmail`, `ZapiWhatsApp`, `TwilioWhatsApp`,
`DisabledWhatsApp` (no-op para começar sem WhatsApp).
