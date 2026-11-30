from __future__ import annotations
from rest_framework.response import Response
from rest_framework import status
from datetime import datetime
from django.utils import timezone
import pytz
from django.contrib.auth.models import User

def tagja(a_user:User, csoportnevek:list[str]):
    return a_user.groups.filter(name__in=csoportnevek).exists()

# def admin(a_user):
#     return tagja(a_user, 'admin')

# def tanar(a_user):
#     return tagja(a_user, 'tanar')

def dictzip(szoveg):
    sorok = szoveg.strip().split('\n')
    mezonevek = sorok[0].strip().split('\t')+['sor']
    rekordok = list(map(lambda sor : dict(zip(mezonevek, sor.strip().split('\t')+[sor])), sorok[1:]))
    return rekordok

def get_or_error(klassz, az_id):
    a_cucc = klassz.objects.filter(id=az_id).first()
    if a_cucc == None:
        print(f"ezt az id-t kérték le a {klassz} classból, de ilyen nincs: {az_id}, ezért kap egy 404-et")
        return (None, Response(status=status.HTTP_404_NOT_FOUND))
    return (a_cucc, None)

def ez_a_tanev():
    most = datetime.now()
    if 9 <= most.month:
        return most.year
    return most.year-1

def evnyito(ev:int):
    return datetime(year=ev, month=9, day=1)

def kov_evnyito(ev:int):
    return datetime(year=ev+1, month=9, day=1)

def evfolyam_szamitas(ev:int):
    """ev: kezdés évének két számjegye (26 -> 2026/2027). 'NY', 9, 10, ... vagy None, ha még nem kezdődött el."""
    most = datetime.now(pytz.timezone('Europe/Budapest'))
    tanev = most.year if most.month >= 9 else most.year - 1
    eltelt = tanev - (2000 + ev)
    if eltelt < 0:
        return None
    if eltelt == 0:
        return 'NY'
    return 8 + eltelt





def timezone_aware_datetime(ev:int, ho:int, nap:int) -> datetime:
    return timezone.make_aware(datetime(ev, ho, nap), timezone=pytz.timezone("Europe/Budapest"))

def szept_1(ev: int) -> datetime:
    return timezone_aware_datetime(ev, 9, 1)

def aug_31(ev: int) -> datetime:
    return timezone_aware_datetime(ev, 8, 31)

def idopont_evparja(dt: datetime):# -> tuple[int, int]:
    return (dt.year-1, dt.year) if dt < szept_1(dt.year) else (dt.year, dt.year+1)

def ovatos_timezone_awareness(dt: datetime) -> datetime:
    return dt if timezone.is_aware(dt) else timezone.make_aware(dt)

def aktualis_tanev_eleje():
    return szept_1(idopont_evparja(ovatos_timezone_awareness(timezone.now()))[0])