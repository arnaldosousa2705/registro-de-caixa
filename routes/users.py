import re
from flask import Blueprint, request, jsonify
from flask_jwt_extended import get_jwt_identity
from werkzeug.security import generate_password_hash
from extensions import db
from models.user import User
from utils.decorators import admin_required

users_bp = Blueprint('users', __name__)

EMAIL_REGEX = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def user_to_dict(user):
    return {
        "id": user.id,
        "email": user.email,
        "role": user.role,
        "active": user.active
    }


@users_bp.route('/users', methods=['GET'])
@admin_required
def list_users():
    users = User.query.order_by(User.id).all()
    return jsonify([user_to_dict(u) for u in users]), 200


@users_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
    data = request.get_json(silent=True)
    if data is None:
        return jsonify({"error": "Nenhum dado enviado."}), 400

    email = data.get('email')
    password = data.get('password')
    role = data.get('role', 'funcionario')

    if not isinstance(email, str) or not EMAIL_REGEX.match(email.strip()):
        return jsonify({"error": "E-mail inválido."}), 400
    email = email.strip()

    if not isinstance(password, str) or len(password) < 6:
        return jsonify({"error": "A senha deve ter no mínimo 6 caracteres."}), 400

    if role not in ['admin', 'funcionario']:
        return jsonify({"error": "Perfil inválido. Use 'admin' ou 'funcionario'."}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({"error": "Já existe um usuário com esse e-mail."}), 400

    novo = User(
        email=email,
        password_hash=generate_password_hash(password),
        role=role
    )
    db.session.add(novo)
    db.session.commit()

    return jsonify(user_to_dict(novo)), 201


@users_bp.route('/users/<int:user_id>/deactivate', methods=['POST'])
@admin_required
def deactivate_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Usuário não encontrado."}), 404

    if user.id == int(get_jwt_identity()):
        return jsonify({"error": "Você não pode desativar a si mesmo."}), 400

    if not user.active:
        return jsonify({"error": "Usuário já está desativado."}), 400

    if user.role == 'admin':
        admins_ativos = User.query.filter_by(role='admin', active=True).count()
        if admins_ativos <= 1:
            return jsonify({"error": "Não é possível desativar o último administrador ativo."}), 400

    user.active = False
    db.session.commit()

    return jsonify(user_to_dict(user)), 200


@users_bp.route('/users/<int:user_id>/activate', methods=['POST'])
@admin_required
def activate_user(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "Usuário não encontrado."}), 404

    user.active = True
    db.session.commit()

    return jsonify(user_to_dict(user)), 200