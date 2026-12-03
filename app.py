from dotenv import load_dotenv
load_dotenv() # Carrega as variáveis do arquivo .env
from flask import Flask, request, jsonify
from flask_cors import CORS
from werkzeug.security import generate_password_hash
import click
from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
from extensions import db, migrate, jwt
from config import DevelopmentConfig
from models.user import User
from models.daily_register import DailyRegister, brazil_now
from models.sale import Sale
from models.withdrawal import Withdrawal
from utils.caixa import fechar_caixas_vencidos

# Imports dos Blueprints
from routes.auth import auth_bp
from routes.daily import daily_bp
from routes.sales import sales_bp
from routes.withdrawals import withdrawals_bp
from routes.reports import reports_bp
from routes.users import users_bp


app = Flask(__name__)
CORS(app)
app.config.from_object(DevelopmentConfig)

db.init_app(app)
migrate.init_app(app, db)
jwt.init_app(app)

app.register_blueprint(auth_bp)
app.register_blueprint(daily_bp)
app.register_blueprint(sales_bp)
app.register_blueprint(withdrawals_bp)
app.register_blueprint(reports_bp)
app.register_blueprint(users_bp)


@app.before_request
def verificar_usuario_ativo():
    # Consultas OPTIONS (preflight do CORS) não levam token: deixa passar
    if request.method == 'OPTIONS':
        return None

    # Barra quem foi desativado, mesmo com token ainda válido
    try:
        verify_jwt_in_request(optional=True)
        identidade = get_jwt_identity()
    except Exception:
        return None  # sem token, inválido ou expirado: a própria rota decide

    if identidade is None:
        return None

    user = db.session.get(User, int(identidade))
    if user is None or not user.active:
        return jsonify({"error": "Usuário desativado ou inexistente."}), 401


@app.before_request
def fechar_caixas_vencidos_antes_da_requisicao():
    fechar_caixas_vencidos()


@app.cli.command("create-admin")
@click.argument("email")
@click.argument("password")
def create_admin(email, password):
    existente = User.query.filter_by(email=email).first()
    if existente:
        if not existente.active:
            existente.active = True
            existente.role = 'admin'
            db.session.commit()
            print(f"Usuário reativado como administrador: {email}")
            return
        print(f"Usuário com email {email} já existe.")
        return

    hashed_password = generate_password_hash(password)
    new_admin = User(email=email, password_hash=hashed_password, role='admin')
    db.session.add(new_admin)
    db.session.commit()
    print(f"Administrador criado com sucesso: {email}")

@app.cli.command("create-user")
@click.argument("email")
@click.argument("password")
@click.option("--role", default="funcionario", type=click.Choice(["admin", "funcionario"]))
def create_user(email, password, role):
    if User.query.filter_by(email=email).first():
        print(f"Usuário com email {email} já existe.")
        return

    hashed_password = generate_password_hash(password)
    new_user = User(email=email, password_hash=hashed_password, role=role)
    db.session.add(new_user)
    db.session.commit()
    print(f"Usuário criado: {email} ({role})")

@app.cli.command("reset-password")
@click.argument("email")
@click.argument("password")
def reset_password(email, password):
    user = User.query.filter_by(email=email).first()
    if not user:
        print(f"Usuário {email} não encontrado.")
        return
    user.password_hash = generate_password_hash(password)
    db.session.commit()
    print(f"Senha redefinida para {email}.")

if __name__ == '__main__':
    app.run(debug=True)