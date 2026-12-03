import pytest
from datetime import date, datetime, timedelta
from werkzeug.security import generate_password_hash
from extensions import db
from models.user import User
from models.daily_register import DailyRegister, brazil_now
from models.sale import Sale
from models.withdrawal import Withdrawal


# ===============================================================
# FIXTURES
# ===============================================================

@pytest.fixture
def funcionario_headers(client, app):
    with app.app_context():
        db.session.add(User(
            email="func@teste.com",
            password_hash=generate_password_hash("123456"),
            role="funcionario"
        ))
        db.session.commit()

    resposta = client.post('/login', json={"email": "func@teste.com", "password": "123456"})
    token = resposta.get_json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _criar_caixa_com_venda(app, dia, valor):
    with app.app_context():
        caixa = DailyRegister(date=dia, status='fechado')
        db.session.add(caixa)
        db.session.flush()
        db.session.add(Sale(date=datetime(dia.year, dia.month, dia.day, 10, 0),
                            amount=valor, payment_method="pix", daily_register_id=caixa.id))
        db.session.commit()


def _criar_caixa_aberto_de_ontem(app):
    ontem = brazil_now().date() - timedelta(days=1)
    with app.app_context():
        caixa = DailyRegister(date=ontem, status='aberto')
        db.session.add(caixa)
        db.session.commit()
        return caixa.id, ontem


# ===============================================================
# BÁSICO
# ===============================================================

def test_se_o_servidor_esta_de_pe(client):
    # Rota protegida sem token deve dar 401
    resposta = client.get('/daily/status')
    assert resposta.status_code == 401


def test_abrir_caixa_com_sucesso(client, auth_headers):
    resposta = client.post('/daily/open', headers=auth_headers)

    assert resposta.status_code == 201
    dados = resposta.get_json()
    assert dados["status"] == "aberto"
    assert "id" in dados
    assert dados["adopted_sales"] == 0


def test_nao_pode_abrir_dois_caixas_no_mesmo_dia(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)

    resposta = client.post('/daily/open', headers=auth_headers)

    assert resposta.status_code == 400
    assert "Já existe um caixa aberto" in resposta.get_json()["error"]


def test_adocao_de_vendas_pendentes(client, auth_headers):
    client.post('/sales', headers=auth_headers, json={"amount": 50.0, "payment_method": "pix"})

    resposta_abertura = client.post('/daily/open', headers=auth_headers)

    dados_abertura = resposta_abertura.get_json()
    assert dados_abertura["adopted_sales"] == 1

    caixa_id = dados_abertura["id"]
    resposta_vendas = client.get(f'/sales?daily_register_id={caixa_id}', headers=auth_headers)

    assert len(resposta_vendas.get_json()["sales"]) == 1
    assert resposta_vendas.get_json()["sales"][0]["amount"] == 50.0


def test_fechar_caixa_com_calculo_de_lucro(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)
    client.post('/sales', headers=auth_headers, json={"amount": 100.0, "payment_method": "dinheiro"})
    client.post('/withdrawals', headers=auth_headers, json={"amount": 30.0, "reason": "Compra de água"})

    resposta = client.post('/daily/close', headers=auth_headers)

    assert resposta.status_code == 200
    dados = resposta.get_json()
    assert dados["status"] == "fechado"
    assert dados["total_sales"] == 100.0
    assert dados["total_withdrawals"] == 30.0
    assert dados["net_total"] == 70.0


def test_nao_pode_registrar_venda_com_valor_negativo(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)

    resposta = client.post('/sales', headers=auth_headers, json={"amount": -50.0, "payment_method": "pix"})

    assert resposta.status_code == 400
    assert "Valor inválido" in resposta.get_json()["error"]


def test_relatorio_mensal_e_anual(client, auth_headers, app):
    with app.app_context():
        caixa_passado = DailyRegister(date=date(2025, 1, 15), status='fechado')
        db.session.add(caixa_passado)
        db.session.flush()
        db.session.add(Sale(date=datetime(2025, 1, 15, 10, 0), amount=500.0,
                            payment_method="pix", daily_register_id=caixa_passado.id))
        db.session.add(Withdrawal(date=datetime(2025, 1, 15, 11, 0), amount=100.0,
                                  reason="Troco", daily_register_id=caixa_passado.id))
        db.session.commit()

    resposta_mensal = client.get('/reports/monthly?year=2025&month=1', headers=auth_headers)

    assert resposta_mensal.status_code == 200
    dados_mensal = resposta_mensal.get_json()
    assert dados_mensal["total_sales"] == 500.0
    assert dados_mensal["total_withdrawals"] == 100.0
    assert dados_mensal["net_total"] == 400.0

    resposta_anual = client.get('/reports/yearly?year=2025', headers=auth_headers)

    assert resposta_anual.status_code == 200
    dados_anual = resposta_anual.get_json()
    assert dados_anual["total_sales"] == 500.0
    assert dados_anual["net_total"] == 400.0


# ===============================================================
# CENÁRIO 1: pendentes
# ===============================================================

def test_pendentes_aparecem_separadas_com_caixa_fechado(client, auth_headers):
    client.post('/sales', headers=auth_headers, json={"amount": 10.0, "payment_method": "pix"})
    client.post('/withdrawals', headers=auth_headers, json={"amount": 5.0, "reason": "Troco"})

    dados = client.get('/sales', headers=auth_headers).get_json()

    assert len(dados["pending_sales"]) == 1
    assert len(dados["pending_withdrawals"]) == 1
    assert dados["sales"] == []
    assert dados["withdrawals"] == []
    assert dados["total_sales"] == 0
    assert dados["net_total"] == 0


def test_pendentes_somem_apos_abrir_caixa_e_entram_no_fechamento(client, auth_headers):
    client.post('/sales', headers=auth_headers, json={"amount": 10.0, "payment_method": "pix"})
    client.post('/withdrawals', headers=auth_headers, json={"amount": 5.0, "reason": "Troco"})

    abertura = client.post('/daily/open', headers=auth_headers).get_json()
    assert abertura["adopted_sales"] == 1
    assert abertura["adopted_withdrawals"] == 1

    dados = client.get(f'/sales?daily_register_id={abertura["id"]}', headers=auth_headers).get_json()
    assert dados["pending_sales"] == []
    assert dados["pending_withdrawals"] == []
    assert len(dados["sales"]) == 1
    assert len(dados["withdrawals"]) == 1

    fechamento = client.post('/daily/close', headers=auth_headers).get_json()
    assert fechamento["total_sales"] == 10.0
    assert fechamento["total_withdrawals"] == 5.0
    assert fechamento["net_total"] == 5.0


def test_pendentes_so_aparecem_na_consulta_de_hoje(client, auth_headers):
    client.post('/sales', headers=auth_headers, json={"amount": 10.0, "payment_method": "pix"})

    dados = client.get('/sales?date=2020-01-01', headers=auth_headers).get_json()

    assert dados["pending_sales"] == []


def test_pendentes_sao_adotadas_uma_unica_vez(client, auth_headers):
    client.post('/sales', headers=auth_headers, json={"amount": 10.0, "payment_method": "pix"})
    client.post('/daily/open', headers=auth_headers)
    client.post('/daily/close', headers=auth_headers)

    segunda_abertura = client.post('/daily/open', headers=auth_headers).get_json()

    assert segunda_abertura["adopted_sales"] == 0


# ===============================================================
# CENÁRIO 2: múltiplos caixas no mesmo dia
# ===============================================================

def test_dois_caixas_no_mesmo_dia_nos_relatorios(client, auth_headers):
    hoje = brazil_now().date()

    client.post('/daily/open', headers=auth_headers)
    client.post('/sales', headers=auth_headers, json={"amount": 20.0, "payment_method": "pix"})
    client.post('/daily/close', headers=auth_headers)

    client.post('/daily/open', headers=auth_headers)
    client.post('/sales', headers=auth_headers, json={"amount": 30.0, "payment_method": "dinheiro"})
    client.post('/daily/close', headers=auth_headers)

    diario = client.get(f'/reports/daily?date={hoje.isoformat()}', headers=auth_headers).get_json()
    assert len(diario["registers"]) == 2
    assert sorted(r["total_sales"] for r in diario["registers"]) == [20.0, 30.0]

    mensal = client.get(f'/reports/monthly?year={hoje.year}&month={hoje.month}', headers=auth_headers).get_json()
    assert mensal["total_sales"] == 50.0

    anual = client.get(f'/reports/yearly?year={hoje.year}', headers=auth_headers).get_json()
    assert anual["total_sales"] == 50.0


def test_get_sales_do_dia_junta_todos_os_caixas(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)
    client.post('/sales', headers=auth_headers, json={"amount": 20.0, "payment_method": "pix"})
    client.post('/daily/close', headers=auth_headers)

    client.post('/daily/open', headers=auth_headers)
    client.post('/sales', headers=auth_headers, json={"amount": 30.0, "payment_method": "pix"})
    client.post('/daily/close', headers=auth_headers)

    dados = client.get('/sales', headers=auth_headers).get_json()

    assert len(dados["sales"]) == 2
    assert dados["total_sales"] == 50.0


def test_pode_reabrir_caixa_depois_de_fechar(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)
    client.post('/daily/close', headers=auth_headers)

    resposta = client.post('/daily/open', headers=auth_headers)

    assert resposta.status_code == 201


# ===============================================================
# CENÁRIO 3: estados inválidos
# ===============================================================

def test_nao_pode_fechar_sem_caixa_aberto(client, auth_headers):
    resposta = client.post('/daily/close', headers=auth_headers)

    assert resposta.status_code == 400
    assert "Não existe caixa aberto" in resposta.get_json()["error"]


def test_status_do_caixa_fechado_e_aberto(client, auth_headers):
    assert client.get('/daily/status', headers=auth_headers).get_json()["status"] == "fechado"

    client.post('/daily/open', headers=auth_headers)
    assert client.get('/daily/status', headers=auth_headers).get_json()["status"] == "aberto"


# ===============================================================
# CENÁRIO 4: fechamento automático de caixa de dia anterior
# ===============================================================

def test_caixa_de_ontem_fecha_sozinho(client, auth_headers, app):
    caixa_id, ontem = _criar_caixa_aberto_de_ontem(app)

    status = client.get('/daily/status', headers=auth_headers).get_json()

    assert status["status"] == "fechado"
    with app.app_context():
        caixa = db.session.get(DailyRegister, caixa_id)
        assert caixa.status == 'fechado'
        assert caixa.closed_at == datetime(ontem.year, ontem.month, ontem.day, 23, 59, 59)


def test_pode_abrir_novo_caixa_depois_do_fechamento_automatico(client, auth_headers, app):
    _criar_caixa_aberto_de_ontem(app)

    resposta = client.post('/daily/open', headers=auth_headers)

    assert resposta.status_code == 201


def test_venda_depois_da_virada_fica_pendente(client, auth_headers, app):
    caixa_id, _ = _criar_caixa_aberto_de_ontem(app)

    client.post('/sales', headers=auth_headers, json={"amount": 10.0, "payment_method": "pix"})

    hoje = client.get('/sales', headers=auth_headers).get_json()
    assert len(hoje["pending_sales"]) == 1
    antigo = client.get(f'/sales?daily_register_id={caixa_id}', headers=auth_headers).get_json()
    assert antigo["sales"] == []


def test_caixa_de_hoje_nao_fecha_sozinho(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)

    status = client.get('/daily/status', headers=auth_headers).get_json()

    assert status["status"] == "aberto"


# ===============================================================
# PERMISSÕES
# ===============================================================

def test_funcionario_nao_acessa_nenhum_relatorio(client, funcionario_headers):
    for url in ['/reports/monthly', '/reports/yearly', '/reports/daily']:
        resposta = client.get(url, headers=funcionario_headers)
        assert resposta.status_code == 403, url
        assert "administradores" in resposta.get_json()["error"]


def test_admin_acessa_relatorios(client, auth_headers):
    for url in ['/reports/monthly', '/reports/yearly', '/reports/daily']:
        assert client.get(url, headers=auth_headers).status_code == 200, url


def test_funcionario_pode_operar_o_caixa(client, funcionario_headers):
    assert client.post('/daily/open', headers=funcionario_headers).status_code == 201

    venda = client.post('/sales', headers=funcionario_headers, json={"amount": 40.0, "payment_method": "pix"})
    assert venda.status_code == 201
    venda_id = venda.get_json()["id"]

    editada = client.put(f'/sales/{venda_id}', headers=funcionario_headers,
                         json={"amount": 45.0, "payment_method": "debito"})
    assert editada.status_code == 200

    assert client.delete(f'/sales/{venda_id}', headers=funcionario_headers).status_code == 200
    assert client.post('/daily/close', headers=funcionario_headers).status_code == 200


def test_rotas_exigem_token(client):
    assert client.get('/sales').status_code == 401
    assert client.post('/daily/open').status_code == 401
    assert client.get('/reports/monthly').status_code == 401


def test_login_com_senha_errada(client, funcionario_headers):
    resposta = client.post('/login', json={"email": "func@teste.com", "password": "errada"})

    assert resposta.status_code == 401


# ===============================================================
# EDIÇÃO E EXCLUSÃO
# ===============================================================

def test_editar_venda_preserva_id_e_data(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)
    original = client.post('/sales', headers=auth_headers, json={"amount": 10.0, "payment_method": "pix"}).get_json()

    editada = client.put(f'/sales/{original["id"]}', headers=auth_headers,
                         json={"amount": 99.0, "payment_method": "credito"}).get_json()

    assert editada["id"] == original["id"]
    assert editada["date"] == original["date"]
    assert editada["amount"] == 99.0
    assert editada["payment_method"] == "credito"


def test_editar_retirada_preserva_id_e_data(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)
    original = client.post('/withdrawals', headers=auth_headers, json={"amount": 5.0, "reason": "Troco"}).get_json()

    editada = client.put(f'/withdrawals/{original["id"]}', headers=auth_headers,
                         json={"amount": 8.0, "reason": "Lanche"}).get_json()

    assert editada["id"] == original["id"]
    assert editada["date"] == original["date"]
    assert editada["amount"] == 8.0
    assert editada["reason"] == "Lanche"


def test_nao_edita_nem_apaga_venda_de_caixa_fechado(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)
    venda = client.post('/sales', headers=auth_headers, json={"amount": 10.0, "payment_method": "pix"}).get_json()
    client.post('/daily/close', headers=auth_headers)

    edicao = client.put(f'/sales/{venda["id"]}', headers=auth_headers,
                        json={"amount": 99.0, "payment_method": "pix"})
    exclusao = client.delete(f'/sales/{venda["id"]}', headers=auth_headers)

    assert edicao.status_code == 400
    assert exclusao.status_code == 400


def test_apagar_venda_atualiza_total_do_fechamento(client, auth_headers):
    client.post('/daily/open', headers=auth_headers)
    venda = client.post('/sales', headers=auth_headers, json={"amount": 100.0, "payment_method": "pix"}).get_json()
    client.post('/sales', headers=auth_headers, json={"amount": 50.0, "payment_method": "pix"})
    client.delete(f'/sales/{venda["id"]}', headers=auth_headers)

    fechamento = client.post('/daily/close', headers=auth_headers).get_json()

    assert fechamento["total_sales"] == 50.0


def test_editar_ou_apagar_inexistente_da_404(client, auth_headers):
    assert client.put('/sales/9999', headers=auth_headers,
                      json={"amount": 1.0, "payment_method": "pix"}).status_code == 404
    assert client.delete('/sales/9999', headers=auth_headers).status_code == 404
    assert client.delete('/withdrawals/9999', headers=auth_headers).status_code == 404


# ===============================================================
# VALIDAÇÕES NO BACKEND
# ===============================================================

def test_venda_rejeita_valores_e_pagamentos_invalidos(client, auth_headers):
    casos = [
        {"amount": 0, "payment_method": "pix"},
        {"amount": "abc", "payment_method": "pix"},
        {"amount": None, "payment_method": "pix"},
        {"amount": 10.0, "payment_method": "cheque"},
        {"payment_method": "pix"},
    ]
    for corpo in casos:
        resposta = client.post('/sales', headers=auth_headers, json=corpo)
        assert resposta.status_code == 400, corpo


def test_retirada_exige_motivo_valido(client, auth_headers):
    casos = [
        {"amount": 5.0},
        {"amount": 5.0, "reason": ""},
        {"amount": 5.0, "reason": "   "},
        {"amount": 5.0, "reason": "x" * 201},
        {"amount": -5.0, "reason": "Troco"},
    ]
    for corpo in casos:
        resposta = client.post('/withdrawals', headers=auth_headers, json=corpo)
        assert resposta.status_code == 400, corpo


def test_filtros_de_data_e_caixa_invalidos(client, auth_headers):
    assert client.get('/sales?date=29-11-2026', headers=auth_headers).status_code == 400
    assert client.get('/sales?date=2026-02-30', headers=auth_headers).status_code == 400
    assert client.get('/sales?daily_register_id=abc', headers=auth_headers).status_code == 400
    assert client.get('/sales?daily_register_id=9999', headers=auth_headers).status_code == 404


# ===============================================================
# RELATÓRIOS: virada de mês e de ano
# ===============================================================

def test_relatorio_mensal_separa_dezembro_de_janeiro(client, auth_headers, app):
    _criar_caixa_com_venda(app, date(2025, 12, 31), 100.0)
    _criar_caixa_com_venda(app, date(2026, 1, 1), 200.0)

    dezembro = client.get('/reports/monthly?year=2025&month=12', headers=auth_headers).get_json()
    janeiro = client.get('/reports/monthly?year=2026&month=1', headers=auth_headers).get_json()

    assert dezembro["total_sales"] == 100.0
    assert janeiro["total_sales"] == 200.0


def test_relatorio_anual_separa_anos(client, auth_headers, app):
    _criar_caixa_com_venda(app, date(2025, 12, 31), 100.0)
    _criar_caixa_com_venda(app, date(2026, 1, 1), 200.0)

    assert client.get('/reports/yearly?year=2025', headers=auth_headers).get_json()["total_sales"] == 100.0
    assert client.get('/reports/yearly?year=2026', headers=auth_headers).get_json()["total_sales"] == 200.0


def test_relatorio_agrupa_pela_data_do_caixa_e_nao_da_venda(client, auth_headers, app):
    with app.app_context():
        caixa = DailyRegister(date=date(2026, 1, 31), status='fechado')
        db.session.add(caixa)
        db.session.flush()
        db.session.add(Sale(date=datetime(2026, 2, 1, 0, 30), amount=80.0,
                            payment_method="pix", daily_register_id=caixa.id))
        db.session.commit()

    janeiro = client.get('/reports/monthly?year=2026&month=1', headers=auth_headers).get_json()
    fevereiro = client.get('/reports/monthly?year=2026&month=2', headers=auth_headers).get_json()

    assert janeiro["total_sales"] == 80.0
    assert fevereiro["total_sales"] == 0


def test_relatorio_ignora_pendentes(client, auth_headers):
    hoje = brazil_now().date()
    client.post('/sales', headers=auth_headers, json={"amount": 70.0, "payment_method": "pix"})

    mensal = client.get(f'/reports/monthly?year={hoje.year}&month={hoje.month}', headers=auth_headers).get_json()

    assert mensal["total_sales"] == 0


def test_relatorios_rejeitam_parametros_invalidos(client, auth_headers):
    assert client.get('/reports/monthly?year=2026&month=13', headers=auth_headers).status_code == 400
    assert client.get('/reports/monthly?year=1999&month=1', headers=auth_headers).status_code == 400
    assert client.get('/reports/yearly?year=abc', headers=auth_headers).status_code == 400
    assert client.get('/reports/daily?date=ontem', headers=auth_headers).status_code == 400

    # ===============================================================
# GESTÃO DE USUÁRIOS: campos novos
# ===============================================================

def test_novos_campos_tem_valores_padrao(app):
    with app.app_context():
        user = User(email="novo@teste.com", password_hash="x", role="funcionario")
        venda = Sale(amount=10.0, payment_method="pix")
        db.session.add_all([user, venda])
        db.session.commit()

        assert user.active is True
        assert venda.user_id is None

        # ===============================================================
# GESTÃO DE USUÁRIOS E AUTORIA
# ===============================================================

def _novo_usuario(client, headers, email="novo@teste.com", senha="123456", role="funcionario"):
    return client.post('/users', headers=headers,
                       json={"email": email, "password": senha, "role": role})


def _id_do_usuario(app, email):
    with app.app_context():
        return User.query.filter_by(email=email).first().id


def test_admin_cria_funcionario_e_ele_consegue_logar(client, auth_headers):
    resposta = _novo_usuario(client, auth_headers)

    assert resposta.status_code == 201
    dados = resposta.get_json()
    assert dados["role"] == "funcionario"
    assert dados["active"] is True
    assert "password_hash" not in dados

    login = client.post('/login', json={"email": "novo@teste.com", "password": "123456"})
    assert login.status_code == 200
    assert login.get_json()["role"] == "funcionario"


def test_admin_cria_outro_admin(client, auth_headers):
    resposta = _novo_usuario(client, auth_headers, email="admin2@teste.com", role="admin")

    assert resposta.status_code == 201
    login = client.post('/login', json={"email": "admin2@teste.com", "password": "123456"})
    assert login.get_json()["role"] == "admin"


def test_funcionario_nao_gerencia_usuarios(client, funcionario_headers):
    assert client.get('/users', headers=funcionario_headers).status_code == 403
    assert _novo_usuario(client, funcionario_headers).status_code == 403
    assert client.post('/users/1/deactivate', headers=funcionario_headers).status_code == 403


def test_rotas_de_usuarios_exigem_token(client):
    assert client.get('/users').status_code == 401
    assert client.post('/users', json={"email": "a@b.com", "password": "123456"}).status_code == 401


def test_criacao_de_usuario_valida_dados(client, auth_headers):
    casos = [
        {"password": "123456"},
        {"email": "sem-arroba", "password": "123456"},
        {"email": "a@b", "password": "123456"},
        {"email": "ok@teste.com"},
        {"email": "ok@teste.com", "password": "12345"},
        {"email": "ok@teste.com", "password": "123456", "role": "dono"},
    ]
    for corpo in casos:
        resposta = client.post('/users', headers=auth_headers, json=corpo)
        assert resposta.status_code == 400, corpo

    assert client.post('/users', headers=auth_headers).status_code == 400


def test_email_duplicado_e_recusado(client, auth_headers):
    assert _novo_usuario(client, auth_headers).status_code == 201
    assert _novo_usuario(client, auth_headers).status_code == 400


def test_lista_de_usuarios_nao_expoe_senha(client, auth_headers):
    resposta = client.get('/users', headers=auth_headers)

    assert resposta.status_code == 200
    usuarios = resposta.get_json()
    assert any(u["email"] == "admin@teste.com" for u in usuarios)
    for u in usuarios:
        assert "password_hash" not in u
        assert "password" not in u


def test_desativar_bloqueia_login_e_token_existente(client, auth_headers, funcionario_headers, app):
    func_id = _id_do_usuario(app, "func@teste.com")
    assert client.get('/daily/status', headers=funcionario_headers).status_code == 200

    resposta = client.post(f'/users/{func_id}/deactivate', headers=auth_headers)
    assert resposta.status_code == 200
    assert resposta.get_json()["active"] is False

    # Token que ainda estava válido deixa de funcionar na hora
    assert client.get('/daily/status', headers=funcionario_headers).status_code == 401
    # E o login é recusado
    login = client.post('/login', json={"email": "func@teste.com", "password": "123456"})
    assert login.status_code == 403


def test_reativar_usuario_devolve_o_acesso(client, auth_headers, funcionario_headers, app):
    func_id = _id_do_usuario(app, "func@teste.com")
    client.post(f'/users/{func_id}/deactivate', headers=auth_headers)

    resposta = client.post(f'/users/{func_id}/activate', headers=auth_headers)

    assert resposta.status_code == 200
    login = client.post('/login', json={"email": "func@teste.com", "password": "123456"})
    assert login.status_code == 200


def test_admin_nao_desativa_a_si_mesmo(client, auth_headers):
    resposta = client.post('/users/1/deactivate', headers=auth_headers)

    assert resposta.status_code == 400
    assert "si mesmo" in resposta.get_json()["error"]


def test_desativar_usuario_inexistente_da_404(client, auth_headers):
    assert client.post('/users/9999/deactivate', headers=auth_headers).status_code == 404
    assert client.post('/users/9999/activate', headers=auth_headers).status_code == 404


def test_venda_guarda_o_autor_do_token_e_ignora_o_corpo(client, funcionario_headers, app):
    # O corpo tenta se passar pelo usuário 1 (admin)
    client.post('/sales', headers=funcionario_headers,
                json={"amount": 10.0, "payment_method": "pix", "user_id": 1})

    func_id = _id_do_usuario(app, "func@teste.com")
    with app.app_context():
        venda = Sale.query.first()
        assert venda.user_id == func_id
        assert venda.user_id != 1


def test_retirada_guarda_o_autor_do_token_e_ignora_o_corpo(client, funcionario_headers, app):
    client.post('/withdrawals', headers=funcionario_headers,
                json={"amount": 5.0, "reason": "Troco", "user_id": 1})

    func_id = _id_do_usuario(app, "func@teste.com")
    with app.app_context():
        retirada = Withdrawal.query.first()
        assert retirada.user_id == func_id
        assert retirada.user_id != 1


def test_listas_mostram_o_autor(client, funcionario_headers):
    client.post('/sales', headers=funcionario_headers, json={"amount": 10.0, "payment_method": "pix"})
    client.post('/withdrawals', headers=funcionario_headers, json={"amount": 5.0, "reason": "Troco"})

    dados = client.get('/sales', headers=funcionario_headers).get_json()

    assert dados["pending_sales"][0]["user"] == "func@teste.com"
    assert dados["pending_withdrawals"][0]["user"] == "func@teste.com"

    def test_preflight_cors_nao_quebra_o_login(client):
        resposta = client.options('/login', headers={
        'Origin': 'http://localhost:5173',
        'Access-Control-Request-Method': 'POST',
        'Access-Control-Request-Headers': 'content-type'
        })

        assert resposta.status_code in (200, 204)