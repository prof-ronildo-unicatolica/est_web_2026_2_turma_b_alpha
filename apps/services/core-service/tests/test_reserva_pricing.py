"""Testes unitarios do motor de preco (S5-03).

Cobrem calcular_preco_reserva (app/services/reserva_service.py) regra a regra:
tarifa de temporada, hospedes por idade, early/late, servicos adicionais e
desconto de tarifa nao reembolsavel (aplicado por ultimo).

Nao dependem de banco: tarifas e servicos sao objetos simples com os mesmos
campos que o motor le.
"""

from dataclasses import fields
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.models.servico_adicional import TipoCobranca
from app.services.reserva_service import (
    EntradaCalculoReserva,
    Hospede,
    ResultadoCalculoReserva,
    calcular_preco_reserva,
)

ZERO = Decimal("0.00")


def _entrada(**alteracoes) -> EntradaCalculoReserva:
    """Entrada padrao: 3 diarias a R$200, 2 adultos, sem nenhum adicional."""
    dados = {
        "preco_diaria": Decimal("200.00"),
        "check_in": date(2026, 12, 10),
        "check_out": date(2026, 12, 13),
        "hospedes": [Hospede(idade=30), Hospede(idade=28)],
        "tarifas_temporada": [],
        "servicos_adicionais": [],
    }
    dados.update(alteracoes)
    return EntradaCalculoReserva(**dados)


def _tarifa(inicio, fim, multiplicador="1.00", preco_diferenciado=None):
    return SimpleNamespace(
        data_inicio=inicio,
        data_fim=fim,
        multiplicador=Decimal(multiplicador),
        preco_diferenciado=(
            Decimal(preco_diferenciado) if preco_diferenciado is not None else None
        ),
    )


def _servico(preco, tipo_cobranca):
    return SimpleNamespace(preco=Decimal(preco), tipo_cobranca=tipo_cobranca)


# --- Caso base: sem criancas, sem early/late, sem servicos, reembolsavel ---


def test_preco_base_apenas_diarias():
    """3 diarias a R$200, 2 adultos, nada mais: total = 3 * 200."""
    resultado = calcular_preco_reserva(_entrada())

    assert resultado.quantidade_diarias == 3
    assert resultado.subtotal_diarias == Decimal("600.00")
    assert resultado.adicional_hospedes == ZERO
    assert resultado.adicional_early_late == ZERO
    assert resultado.total_servicos == ZERO
    assert resultado.desconto_nao_reembolsavel == ZERO
    assert resultado.total == Decimal("600.00")


def test_preco_usa_tarifa_de_temporada_com_multiplicador():
    """Noites dentro da temporada pagam base * multiplicador; as demais, a base."""
    tarifa = _tarifa(date(2026, 12, 10), date(2026, 12, 11), multiplicador="1.50")

    resultado = calcular_preco_reserva(_entrada(tarifas_temporada=[tarifa]))

    # noites 10 e 11: 300 + 300; noite 12 (fora da temporada): 200
    assert resultado.subtotal_diarias == Decimal("800.00")
    assert resultado.total == Decimal("800.00")


def test_preco_diferenciado_da_temporada_substitui_a_base():
    """Se a tarifa tem preco_diferenciado, ele vale no lugar de base * multiplicador."""
    tarifa = _tarifa(
        date(2026, 12, 10),
        date(2026, 12, 12),
        multiplicador="2.00",
        preco_diferenciado="350.00",
    )

    resultado = calcular_preco_reserva(_entrada(tarifas_temporada=[tarifa]))

    assert resultado.subtotal_diarias == Decimal("1050.00")


def test_tarifa_fora_do_periodo_nao_altera_o_preco():
    tarifa = _tarifa(date(2027, 1, 1), date(2027, 1, 10), multiplicador="3.00")

    resultado = calcular_preco_reserva(_entrada(tarifas_temporada=[tarifa]))

    assert resultado.subtotal_diarias == Decimal("600.00")


def test_arredondamento_meio_para_cima_em_duas_casas():
    """100.05 * 1.10 = 110.055 por noite; 3 noites = 330.165 -> 330.17."""
    tarifa = _tarifa(date(2026, 12, 10), date(2026, 12, 12), multiplicador="1.10")

    resultado = calcular_preco_reserva(
        _entrada(preco_diaria=Decimal("100.05"), tarifas_temporada=[tarifa])
    )

    assert resultado.subtotal_diarias == Decimal("330.17")


# --- Criancas: bebe (0-5) gratis, crianca (6-12) a 50% ---


def test_bebe_de_0_a_5_anos_e_gratuito():
    hospedes = [Hospede(idade=30), Hospede(idade=0), Hospede(idade=5)]

    resultado = calcular_preco_reserva(_entrada(hospedes=hospedes))

    assert resultado.adicional_hospedes == ZERO
    assert resultado.total == Decimal("600.00")


def test_crianca_de_6_a_12_anos_paga_metade():
    """Cada crianca paga 50% do subtotal das diarias (600 -> 300)."""
    hospedes = [Hospede(idade=30), Hospede(idade=8)]

    resultado = calcular_preco_reserva(_entrada(hospedes=hospedes))

    assert resultado.adicional_hospedes == Decimal("300.00")
    assert resultado.total == Decimal("900.00")


def test_duas_criancas_pagam_metade_cada_uma():
    hospedes = [Hospede(idade=30), Hospede(idade=7), Hospede(idade=12)]

    resultado = calcular_preco_reserva(_entrada(hospedes=hospedes))

    assert resultado.adicional_hospedes == Decimal("600.00")


def test_crianca_de_13_anos_conta_como_adulto_sem_adicional():
    """Fronteira: 13 anos ja e adulto. Adulto nao gera adicional (esta na diaria)."""
    hospedes = [Hospede(idade=30), Hospede(idade=13)]

    resultado = calcular_preco_reserva(_entrada(hospedes=hospedes))

    assert resultado.adicional_hospedes == ZERO


def test_fronteira_5_anos_e_gratuito_e_6_anos_paga_metade():
    """Fronteira exata entre bebe (gratis) e crianca (50%)."""
    com_5_anos = calcular_preco_reserva(
        _entrada(hospedes=[Hospede(idade=30), Hospede(idade=5)])
    )
    com_6_anos = calcular_preco_reserva(
        _entrada(hospedes=[Hospede(idade=30), Hospede(idade=6)])
    )

    assert com_5_anos.adicional_hospedes == ZERO
    assert com_6_anos.adicional_hospedes == Decimal("300.00")


# --- Early check-in / late check-out: +30% da primeira diaria ---


def test_early_check_in_adiciona_30_porcento():
    resultado = calcular_preco_reserva(_entrada(early_check_in=True))

    assert resultado.adicional_early_late == Decimal("60.00")
    assert resultado.total == Decimal("660.00")


def test_late_check_out_adiciona_30_porcento():
    resultado = calcular_preco_reserva(_entrada(late_check_out=True))

    assert resultado.adicional_early_late == Decimal("60.00")
    assert resultado.total == Decimal("660.00")


def test_early_e_late_juntos_somam_30_porcento_cada():
    """Regra atual do codigo: os dois somam (30% + 30% da primeira diaria)."""
    resultado = calcular_preco_reserva(
        _entrada(early_check_in=True, late_check_out=True)
    )

    assert resultado.adicional_early_late == Decimal("120.00")
    assert resultado.total == Decimal("720.00")


def test_early_late_usam_o_preco_da_primeira_diaria_com_temporada():
    """A base dos 30% e a primeira noite, ja com a tarifa de temporada aplicada."""
    tarifa = _tarifa(date(2026, 12, 10), date(2026, 12, 10), multiplicador="2.00")

    resultado = calcular_preco_reserva(
        _entrada(tarifas_temporada=[tarifa], early_check_in=True)
    )

    # primeira diaria = 400; 30% = 120
    assert resultado.adicional_early_late == Decimal("120.00")


# --- Servicos adicionais: soma direta ---


def test_um_servico_adicional_e_somado_ao_total():
    servico = _servico("50.00", TipoCobranca.TAXA_UNICA)

    resultado = calcular_preco_reserva(_entrada(servicos_adicionais=[servico]))

    assert resultado.total_servicos == Decimal("50.00")
    assert resultado.total == Decimal("650.00")


def test_varios_servicos_adicionais_somam_corretamente():
    servicos = [
        _servico("20.00", TipoCobranca.POR_DIARIA),  # 3 diarias -> 60
        _servico("15.00", TipoCobranca.POR_PESSOA),  # 2 hospedes -> 30
        _servico("50.00", TipoCobranca.TAXA_UNICA),  # 50
    ]

    resultado = calcular_preco_reserva(_entrada(servicos_adicionais=servicos))

    assert resultado.total_servicos == Decimal("140.00")
    assert resultado.total == Decimal("740.00")


def test_sem_servicos_adicionais_nao_altera_total():
    resultado = calcular_preco_reserva(_entrada(servicos_adicionais=[]))

    assert resultado.total_servicos == ZERO
    assert resultado.total == resultado.subtotal_diarias


# --- Nao reembolsavel: -10%, aplicado por ultimo ---


def test_nao_reembolsavel_aplica_desconto_de_10_porcento():
    resultado = calcular_preco_reserva(_entrada(nao_reembolsavel=True))

    assert resultado.desconto_nao_reembolsavel == Decimal("60.00")
    assert resultado.total == Decimal("540.00")


def test_reembolsavel_nao_recebe_desconto():
    resultado = calcular_preco_reserva(_entrada(nao_reembolsavel=False))

    assert resultado.desconto_nao_reembolsavel == ZERO


def test_nao_reembolsavel_e_aplicado_depois_de_criancas_e_servicos():
    """O desconto de 10% incide sobre o total ja com criancas, early e servicos."""
    resultado = calcular_preco_reserva(
        _entrada(
            hospedes=[Hospede(idade=30), Hospede(idade=8)],
            early_check_in=True,
            servicos_adicionais=[_servico("50.00", TipoCobranca.TAXA_UNICA)],
            nao_reembolsavel=True,
        )
    )

    # 600 (diarias) + 300 (crianca) + 60 (early) + 50 (servico) = 1010
    assert resultado.desconto_nao_reembolsavel == Decimal("101.00")
    assert resultado.total == Decimal("909.00")


# --- Combinacoes e cenarios completos ---


def test_cenario_completo_com_todas_as_regras_combinadas():
    """Bebe + crianca + early + late + servicos + nao reembolsavel, tudo junto."""
    resultado = calcular_preco_reserva(
        _entrada(
            hospedes=[
                Hospede(idade=30),
                Hospede(idade=28),
                Hospede(idade=3),
                Hospede(idade=9),
            ],
            early_check_in=True,
            late_check_out=True,
            servicos_adicionais=[
                _servico("20.00", TipoCobranca.POR_DIARIA),  # 3 * 20 = 60
                _servico("50.00", TipoCobranca.TAXA_UNICA),  # 50
                _servico("10.00", TipoCobranca.POR_PESSOA),  # 4 * 10 = 40
            ],
            nao_reembolsavel=True,
        )
    )

    assert resultado.quantidade_diarias == 3
    assert resultado.subtotal_diarias == Decimal("600.00")
    assert resultado.adicional_hospedes == Decimal("300.00")
    assert resultado.adicional_early_late == Decimal("120.00")
    assert resultado.total_servicos == Decimal("150.00")
    # subtotal = 600 + 300 + 120 + 150 = 1170
    assert resultado.desconto_nao_reembolsavel == Decimal("117.00")
    assert resultado.total == Decimal("1053.00")


def test_resultado_expoe_cada_componente_separadamente():
    """O retorno estruturado permite auditar cada parcela, nao so o total."""
    resultado = calcular_preco_reserva(
        _entrada(
            hospedes=[Hospede(idade=30), Hospede(idade=8)],
            early_check_in=True,
            servicos_adicionais=[_servico("50.00", TipoCobranca.TAXA_UNICA)],
            nao_reembolsavel=True,
        )
    )

    assert isinstance(resultado, ResultadoCalculoReserva)
    nomes = {campo.name for campo in fields(resultado)}
    assert nomes == {
        "quantidade_diarias",
        "subtotal_diarias",
        "adicional_hospedes",
        "adicional_early_late",
        "total_servicos",
        "desconto_nao_reembolsavel",
        "total",
    }

    soma_das_parcelas = (
        resultado.subtotal_diarias
        + resultado.adicional_hospedes
        + resultado.adicional_early_late
        + resultado.total_servicos
        - resultado.desconto_nao_reembolsavel
    )
    assert resultado.total == soma_das_parcelas
    
