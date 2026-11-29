from dotenv import load_dotenv
load_dotenv()  # precisa vir antes de importar config/app

import pytest
from config import DevelopmentConfig

# Troca o banco ANTES de importar o app, que é quando a conexão é criada
DevelopmentConfig.SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"

from app import app as flask_app
from extensions import db
from models.user import User
from werkzeug.security import generate_password_hash
from flask_jwt_extended import create_access_token


@pytest.fixture
def app():
    flask_app.config.update({
        "TESTING": True,
        "JWT_SECRET_KEY": "chave-de-teste-segura-com-mais-de-32-bytes",
    })

    with flask_app.app_context():
        # Trava de segurança: nunca roda contra um banco em arquivo
        assert db.engine.url.database in (None, "", ":memory:"), \
            f"Os testes estão apontando para um banco real: {db.engine.url}"

        db.create_all()

        admin = User(
            email="admin@teste.com",
            password_hash=generate_password_hash("senha123"),
            role="admin"
        )
        db.session.add(admin)
        db.session.commit()

        yield flask_app

        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_headers(app):
    with app.app_context():
        token = create_access_token(identity="1", additional_claims={"role": "admin"})
        return {"Authorization": f"Bearer {token}"}