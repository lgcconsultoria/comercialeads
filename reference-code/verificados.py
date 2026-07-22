#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Leituras CONFIRMADAS no texto do contrato assinado.

Cada linha aqui foi lida no PDF/RTF, teve a aritmética conferida contra o valor
global e traz o trecho que a sustenta. Onde o contrato não permite apurar o
preço mensal por veículo (precificação por hora/diária), está marcado como tal
em vez de estimado.
"""

VERIFICADOS = {
 # ---------------- ACIMA DE R$ 14.300 / veículo / mês ----------------
 "07387525000170-2-000213/2025": dict(
     veiculos=7, unitario=15000.00, tipo="Camionete 4x4 cabine dupla",
     ressalva="", limpo=True,
     conta="7 veíc × 12 meses × R$ 15.000,00 = R$ 1.260.000,00",
     trecho='"QUANT DE VEICULO | VALOR UNIT MENSAL POR VEICULO | VALOR TOTAL MENSAL | '
            'QUANT DE MESES | VALOR TOTAL" → "MES 7 15.000,00 | 105.000,00 12 1.260.000,00". '
            'Objeto: "VEICULO 4X4, CABINE DUPLA, MOTOR 2.8L DIESEL 204CV... '
            'DIMENSOES DA CACAMBA: 1.569mm". Combustível e condutor por conta da contratante.'),
 "46634481000198-2-001993/2025": dict(
     veiculos=1, unitario=15300.00, tipo="Pick-up cabine dupla 4x4",
     ressalva="Viatura policial adaptada (grafismo, sinalizador, rádio)", limpo=False,
     conta="1 veíc × 24 meses × R$ 15.300,00 = R$ 367.200,00",
     trecho='"ITEM 1 | QTDE 24 | UN: Mês | VEÍCULO 0 KM TIPO PICK-UP ADAPTADA PARA '
            'VIATURA TIPO POLICIAL | VALOR MENSAL R$ 15.300,00 | VALOR TOTAL R$ 367.200,00". '
            'ATENÇÃO: a coluna QTDE (24) são MESES, não veículos.'),
 "06553523000141-2-000015/2026": dict(
     veiculos=2, unitario=15889.10, tipo="Pick-up 4x4 a diesel",
     ressalva="Preço INCLUI MOTORISTA, seguro total e manutenção — não é locação seca",
     limpo=False,
     conta="2 veíc × 12 meses × R$ 15.889,10 = R$ 381.338,40",
     trecho='Cláusula 14.1: "valor Global dos 02 veículos R$ 381.338,40; Valor unitário '
            '01 veículo R$ 15.889,10; valor anual 01 veículo R$ 190.669,20". '
            'Objeto: "locação de veículos automotivos COM MOTORISTA, sem combustível".'),
 "07954480000179-2-017788/2026": dict(
     veiculos=1, unitario=14740.00, tipo="Pick-up 4x4 cabine simples",
     ressalva="Rabecão adaptado com baú (medicina legal) — veículo especial", limpo=False,
     conta="1 veíc × 12 meses × R$ 14.740,00 = R$ 176.880,00",
     trecho='"QUANTIDADE DE VEÍCULOS | MESES | VALOR MENSAL | VALOR TOTAL/ANUAL" → '
            '"01 | 12 | R$ 14.740,00 | R$ 176.880,00". Marca: FORD RANGER CHASSI CABINE '
            '4X4 ADAPTADA COM BAÚ. Obs.: a cláusula 4.1.2 fala em "quatro veículos", mas '
            'o TR e a planilha dizem 01 — e só com 1 a aritmética fecha.'),
 "06553499000140-2-000001/2026": dict(
     veiculos=1, unitario=18000.00, tipo="SUV 4x4 7 lugares",
     ressalva="NÃO é camionete — SUV", limpo=False,
     conta="1 veíc × 12 meses × R$ 18.000,00 = R$ 216.000,00",
     trecho='"ITEM 1 | QUANTIDADE 01 | UNIDADE: Mês | VALOR MENSAL R$ 18.000,00 | '
            'VALOR ANUAL R$ 216.000,00". Objeto: "VEÍCULO TIPO SUV... Tração mínima 4x4... '
            'Capacidade mínima 7 lugares (zero km)(sem motorista)".'),
 "76105535000199-2-000323/2026": dict(
     veiculos=2, unitario=19850.00, tipo="SUV 4x4 grande porte",
     ressalva="NÃO é camionete — viatura SUV da Ronda Municipal (ROMU)", limpo=False,
     conta="2 veíc × 24 meses × R$ 19.850,00 = R$ 952.800,00",
     trecho='"**A locação compreende 02 (dois) veículos por 24 meses, totalizando a '
            'quantidade de 48 meses." + linha do item: "Mês | 48 | R$19.850,00 | '
            'R$952.800,00". Objeto: "VIATURA SUV DE GRANDE PORTE 4X4 CARACTERIZADOS... (ROMU)".'),
 "05054994000142-2-000003/2026": dict(
     veiculos=2, unitario=19400.00, tipo="SUV 4x4 blindado",
     ressalva="NÃO é camionete — SUV 7 lugares com blindagem nível III-A", limpo=False,
     conta="2 veíc × R$ 19.400,00 = R$ 38.800,00/mês × 24 meses = R$ 931.200,00",
     trecho='"01 | SUV 7 lugares, zero km, com blindagem total nível III-A | 2 | '
            'R$ 19.400,00 | R$ 38.800,00 | R$ 465.600,00" — "VALOR TOTAL 24 MESES '
            'R$ 931.200,00".'),

 # ---------------- ABAIXO DO PISO (referência de mercado) ----------------
 "07616162000106-2-000390/2025": dict(
     veiculos=3, unitario=14100.00, tipo="Pick-up camionete 4x4 cabine dupla",
     ressalva="Perde o piso por R$ 200", limpo=True,
     conta="3 veíc × 12 meses × R$ 14.100,00 = R$ 507.600,00",
     trecho='Linha do item: "... | MES | 3 | 12 | R$14.100,00 | 507.600,00". '
            'O PNCP publica "valor unitário homologado" de R$ 1.071.600 — é o LOTE.'),
 "24672727000183-2-000016/2025": dict(
     veiculos=2, unitario=13126.50, tipo="SUV 4x4 7 lugares",
     ressalva="NÃO é camionete. Valor pós-reajuste; o original era R$ 12.490,00",
     limpo=False,
     conta="2 veíc × R$ 157.518,03 (anual) = R$ 315.036,06",
     trecho='"ITEM 01 | QTD 2,00 | LOCAÇÃO DE SUV ESPORTIVO 4X4 07 LUGARES DIESEL SEM '
            'MOTORISTA | VALOR UNITÁRIO R$ 157.518,03 | VALOR TOTAL R$ 315.036,06". '
            'É 1º Termo Aditivo de prorrogação.'),
 "35747782000101-2-000027/2026": dict(
     veiculos=5, unitario=8300.00, tipo="Camionete/pick-up 4x4 cabine dupla",
     ressalva="", limpo=True,
     conta="5 veíc × 12 meses × R$ 8.300,00 = R$ 498.000,00/ano × 2 anos = R$ 996.000,00",
     trecho='"1 | 24489-9 | VEICULO UTILITARIO CAMINHONETE/PICK UP GM CHEVROLET S10 '
            'PICK-UP WT 4X4 CD DIES. MEC | 5 | R$ 8.300,00 | R$ 41.500,00" — '
            '"VALOR ANUAL R$ 498.000,00".'),
 "10565000000192-2-000213/2025": dict(
     veiculos=3, unitario=7599.95, tipo="Camionete 4x4 carroceria aberta cabine dupla",
     ressalva="", limpo=True,
     conta="3 veíc × R$ 7.599,95 = R$ 22.799,85/mês × 12 = R$ 273.598,20",
     trecho='"1 | veiculo misto-caminhonete 4x4, carroceria aberta, cabine dupla | 3 | '
            'FIAT/TITANO | R$7.599,95 | R$22.799,85 | R$273.598,20". Sem motorista, '
            'sem combustível, km livre.'),
 "03347101000121-2-000191/2025": dict(
     veiculos=4, unitario=11200.00, tipo="Camionete (picape) 4x4",
     ressalva="Frota mista: 3 veíc a R$ 7.999,00 + 1 a R$ 11.200,00", limpo=True,
     conta="3 × 12 × 7.999 + 1 × 12 × 11.200 = R$ 422.364,00",
     trecho='"|01|12|R$ 7.999,00|R$ 95.988,00|" e "|01|12|R$ 11.200,00|R$ 134.400,00|". '
            'Objeto: "CAMIONETE (PICAPE), SEM MOTORISTA... TRAÇÃO 4X4".'),

 # ---------------- NÃO APURÁVEL ----------------
 "05131081000182-2-000012/2026": dict(
     veiculos=3, unitario=None, tipo="Camionete 4x4 cabine dupla",
     ressalva="PREÇO POR HORA (R$ 96,00/h) — não há mensalidade contratada",
     limpo=False,
     conta="7.200 horas × R$ 96,00 = R$ 691.200,00",
     trecho='"sendo 03 (três) unidades" + "SERVIÇO | QTD. 7.200 | UNIDADE: HORA | '
            'PREÇO UNIT. R$ 96,00 | PREÇO TOTAL R$ 691.200,00". Se as 7.200h forem '
            'consumidas em 12 meses pelos 3 veículos = 200h/veíc/mês ≈ R$ 19.200 — '
            'mas isso é execução, não preço contratado.'),
 "10221281000166-2-000001/2026": dict(
     veiculos=None, unitario=None, tipo="Pick-up 4x4 (contrato misto)",
     ressalva="PREÇO POR DIÁRIA (R$ 599,00) e contrato misto (pick-up + passeio + lancha)",
     limpo=False,
     conta="720 diárias × R$ 599,00 = R$ 431.280,00 (pick-up) + 480 × R$ 349,00 (passeio)",
     trecho='"01 | ... | SERVIÇO | 720 | DIÁRIA | 599,00 | 431.280,00". Objeto inclui '
            '"embarcações, tipo lancha (com condutor)". Nº de veículos não consta.'),
}
