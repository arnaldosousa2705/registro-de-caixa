from datetime import datetime, time
from extensions import db
from models.daily_register import DailyRegister, brazil_now


def fechar_caixas_vencidos():
    hoje = brazil_now().date()
    vencidos = DailyRegister.query.filter(
        DailyRegister.status == 'aberto',
        DailyRegister.date < hoje
    ).all()

    for caixa in vencidos:
        caixa.status = 'fechado'
        caixa.closed_at = datetime.combine(caixa.date, time(23, 59, 59))

    if vencidos:
        db.session.commit()