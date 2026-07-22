# 01 — Visão geral e tese de negócio

## O problema que resolvemos

Vender serviços para empresas que atuam com o setor público é difícil porque é
difícil *encontrá-las no momento certo*. Quando uma empresa acaba de vencer uma
licitação ou assinar um contrato novo, ela:

- tem caixa entrando (contrato assinado = receita contratada);
- muitas vezes precisa de fornecedores, consultoria, assessoria, capital de giro,
  seguro-garantia, veículos, mão de obra, etc. para executar o contrato;
- está num momento de decisão e receptividade.

Esse é o momento ideal para oferecer serviço. Mas essa informação está espalhada em
milhares de contratos publicados todo dia no PNCP. Ninguém consegue acompanhar
manualmente.

## A tese

> Uma empresa que **já venceu licitação e assinou contrato** é um lead qualificado:
> existe, fatura, tem capacidade de habilitação e opera no setor público.

O sistema transforma o fluxo público de contratos numa **esteira de leads
qualificados**, priorizados por valor, objeto, região e recência.

## O que o sistema entrega

1. **Descoberta.** Varre o PNCP diariamente e captura contratos novos e licitações
   vencidas, com a empresa contratada identificada (CNPJ, razão social).
2. **Qualificação.** Filtra por valor (mín/máx), objeto (o que a empresa faz), UF e
   data de assinatura. Ex.: "empresas que assinaram contratos de locação de veículos
   acima de R$ 200 mil em SC no último trimestre".
3. **Organização.** Cada empresa vira um lead no CRM, com o histórico de todos os
   contratos que ela ganhou (timeline).
4. **Ativação.** Quando um lead relevante aparece, o sistema avisa (e-mail/WhatsApp)
   e prepara um rascunho de contato personalizado — que o usuário aprova e envia.
5. **Acompanhamento.** O CRM move o lead pelo funil até virar cliente.

## Exemplos de uso real (do próprio usuário)

- "Quero os contratos que foram assinados **até 02/2025**." → filtro por
  `data_assinatura <= 2025-02-28`.
- "Contratos num **período**." → filtro `data_assinatura BETWEEN a AND b`.
- "Filtrar por **valor mínimo e máximo** e por **objeto**." → filtros combinados.
- "Toda vez que uma empresa **ganhar uma licitação ou assinar novo contrato**, ser
  avisado." → coleta diária + evento + alerta.
- "Alimentar um **CRM** e avançar entrando em contato por e-mail e WhatsApp." →
  funil + gerador de outreach com aprovação.

## Fonte de dados

**PNCP — Portal Nacional de Contratações Públicas** (`pncp.gov.br`). É o repositório
oficial e obrigatório de contratações públicas do Brasil (Lei 14.133/2021). API
pública, dados abertos. Cobre contratos, atas de registro de preço, editais e a
maioria dos órgãos das três esferas (federal, estadual, municipal).

Fontes complementares possíveis (fase futura, não no MVP): Portal da Transparência,
Compras.gov.br (SIASG), diários oficiais (DOU/DJEN), Receita Federal (CNPJ) para
enriquecer dados de contato da empresa.

## Métrica de sucesso do produto

- Nº de leads qualificados capturados por dia.
- % de leads com dado de contato enriquecido (e-mail/telefone da empresa).
- Nº de rascunhos de outreach aprovados e enviados.
- Taxa de resposta e de conversão do funil.
