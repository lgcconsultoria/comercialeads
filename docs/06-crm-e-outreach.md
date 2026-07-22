# 06 — CRM e outreach

## Funil

Estados do lead (coluna `status` em `leads`):

```
novo → qualificado → contatado → em_negociacao → ganho
                                              └─> perdido
```

- **novo** — empresa recém-capturada, ainda não avaliada.
- **qualificado** — passou nos critérios (valor, objeto, situação cadastral ativa).
- **contatado** — outreach enviado (e-mail/WhatsApp aprovado e disparado).
- **em_negociacao** — respondeu / conversa em andamento.
- **ganho / perdido** — desfecho.

## Tela do lead (o que mostrar)

- Cabeçalho: razão social, CNPJ, UF, situação cadastral, **valor total já
  contratado com o poder público** e nº de contratos.
- **Timeline** (`lead_eventos`): cada contrato assinado, cada vitória nova, cada
  contato feito, em ordem cronológica. É o argumento de venda — mostra que a empresa
  está ativa e ganhando.
- Contato: e-mail/telefone (de `empresas`, enriquecido). Botão "enriquecer" se
  faltar.
- Rascunhos de outreach (`outreach_drafts`) com status.
- Notas livres.

## Geração de outreach (rascunho, nunca envio automático)

Quando o usuário clica "gerar contato" num lead (ou o notificador gera para leads
acima do limite), o sistema cria um `outreach_draft`:

1. Monta o contexto do lead: empresa, o que ela ganhou (objeto do contrato mais
   recente), órgão, valor, data.
2. Gera **e-mail** (assunto + corpo) e/ou **mensagem de WhatsApp** personalizados. O
   corpo deve: cumprimentar pelo nome da empresa, referenciar o contrato específico
   ("vi que vocês assinaram contrato de X com Y"), apresentar a proposta de valor do
   nosso serviço, e ter uma CTA leve (uma pergunta, não uma venda dura).
3. Salva com `status = 'a_aprovar'`.

O texto pode ser gerado por template com variáveis **ou** por LLM (se você integrar
uma API de modelo). Comece com **templates parametrizados** — previsíveis e sem
custo. Deixe a geração por IA como opção plugável.

### Exemplo de template de e-mail

```
Assunto: Parabéns pelo contrato com {{orgao}} — uma ideia para {{empresa}}

Olá, equipe da {{empresa}},

Vi que vocês assinaram recentemente um contrato de {{objeto_curto}} com
{{orgao}} ({{uf}}). Parabéns pela conquista.

Trabalhamos com {{nossa_proposta}} para empresas que atuam com o setor
público, ajudando a {{beneficio}}. Faz sentido conversarmos 15 minutos
para ver se conseguimos apoiar a execução desse contrato?

Fico à disposição.
{{assinatura}}

---
Se preferir não receber estes contatos, responda "sair" que removemos seu
e-mail da nossa lista.
```

> O rodapé de opt-out é **obrigatório** (ver `docs/08-lgpd-e-boas-praticas.md`).

## Aprovar e enviar

- Na tela do lead, o usuário vê o rascunho, edita se quiser, e clica **Aprovar**
  (`status = aprovado`). Só então o botão **Enviar** fica ativo.
- Enviar dispara pelo canal (e-mail via Resend/SMTP; WhatsApp via provedor) e marca
  `status = enviado`, `enviado_em = now()`, e grava um `lead_evento(tipo='contato')`
  que move o lead para `contatado`.
- Registre bounce/erro de envio e não reenvie automaticamente.

## Regras de negócio do funil

- Um lead só recebe **um** outreach por canal por vez em aberto (não empilhe
  rascunhos duplicados).
- Empresa com `situacao_cadastral` diferente de "ativa" não gera outreach.
- Respeite opt-out: se o e-mail respondeu "sair"/"descadastrar", marque a empresa e
  nunca mais gere rascunho para ela.
