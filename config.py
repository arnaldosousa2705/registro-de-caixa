from datetime import timedelta
import os

class Config:
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "troque-isto-depois")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=10)

class DevelopmentConfig(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite:///loja.db"
    DEBUG = True

class ProductionConfig(Config):
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")
    DEBUG = False