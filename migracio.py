"""Csoportkapcsolatok feltöltése Django shellből.

Az alapértelmezett proba=True nem módosít adatot. A proba=False az üres FK-kat
és hiányzó több-több kapcsolatokat tölti fel; meglévő kapcsolatot nem töröl.
A minden() a régi FK-k által használt hiányzó csoportokat is létrehozza.
A minden() az egyes kapcsolattípusokat külön tranzakcióban kezeli.
"""

import re

from django.contrib.auth.models import Group
from django.db import transaction

from APP.models import Git, HaziCsoport, Kituzes, Tanit
from app_naplo.models import Dolgozat, Lezaras, NaploCsoport


def hianyzo_csoportok(proba=True):
    """A régi csoport-FK-k alapján létrehozza a hiányzó csoportpárokat."""
    hazicsoport_ids = set(Tanit.objects.values_list('csoport_id', flat=True))
    hazicsoport_ids.update(Kituzes.objects.values_list('group_id', flat=True))
    naplocsoport_ids = set(Dolgozat.objects.values_list('osztaly_id', flat=True))
    naplocsoport_ids.update(Lezaras.objects.values_list('csoport_id', flat=True))

    eredmeny = {}
    with transaction.atomic():
        for modell, group_ids in ((HaziCsoport, hazicsoport_ids), (NaploCsoport, naplocsoport_ids)):
            csoportok = Group.objects.filter(pk__in=group_ids).exclude(
                pk__in=modell.objects.values_list('group_id', flat=True)
            ).order_by('pk')
            uj = []
            kihagyott = []
            for group in csoportok:
                if group.name in ('tanar', 'adminisztrator'):
                    kihagyott.append(f'Group id={group.pk}, név={group.name}: jogosultsági csoport')
                    continue
                egyezes = re.match(r'^([0-9]{2})\.[A-Za-z]', group.name)
                ev = int(egyezes.group(1)) if egyezes else 0
                defaults = {'ev': ev, 'szekcio': '-', 'tagozat': '-', 'egyeb': '-'}
                if not proba:
                    _, created = modell.objects.get_or_create(group=group, defaults=defaults)
                    if not created:
                        continue
                uj.append({'group_id': group.pk, 'group_nev': group.name, 'ev': ev})

            eredmeny[modell.__name__] = {'csoportok': uj, 'kihagyott': kihagyott}

    for nev, adatok in eredmeny.items():
        print(f"\n{nev}: {'létrehozandó' if proba else 'létrehozott'} párok: {len(adatok['csoportok'])}")
        for sor in adatok['csoportok']:
            print(f"  Group id={sor['group_id']}, név={sor['group_nev']}, ev={sor['ev']}"
                  + (' (az év javítandó)' if sor['ev'] == 0 else ''))
        for sor in adatok['kihagyott']:
            print(f'  Kihagyva: {sor}')

    return eredmeny


def _jelentes(nev, proba, feltoltendo, hianyzo, elteresek):
    print(f"\n{nev} ({'próba' if proba else 'mentés'}):")
    print(f"  {'Feltöltendő' if proba else 'Feltöltött'}: {len(feltoltendo)}")
    print(f"  Hiányzó vagy nem egyértelmű megfeleltetés: {len(hianyzo)}")
    for sor in hianyzo:
        print(f"    {sor}")
    print(f"  Eltérő, meglévő kapcsolat: {len(elteresek)}")
    for sor in elteresek:
        print(f"    {sor}")
    return {
        'feltoltott_vagy_feltoltendo': len(feltoltendo),
        'hianyzo_vagy_nem_egyertelmu': hianyzo,
        'elteresek': elteresek,
    }


def _fk_atvezetes(model, regi_mezo, uj_mezo, csoportmodell, proba):
    parok = dict(csoportmodell.objects.values_list('group_id', 'id'))
    regi_id = f'{regi_mezo}_id'
    uj_id = f'{uj_mezo}_id'
    feltoltendo, hianyzo, elteresek = [], [], []

    with transaction.atomic():
        for rekord in model.objects.values_list('pk', regi_id, uj_id).iterator():
            pk, group_id, jelenlegi = rekord
            cel = parok.get(group_id)
            if cel is None:
                hianyzo.append(f'{model.__name__} id={pk}, Group id={group_id}')
            elif jelenlegi is None:
                feltoltendo.append((pk, group_id, cel))
            elif jelenlegi != cel:
                elteresek.append(
                    f'{model.__name__} id={pk}, Group id={group_id}, '
                    f'meglévő {uj_mezo}_id={jelenlegi}, elvárt={cel}'
                )

        if not proba:
            for pk, group_id, cel in feltoltendo:
                szam = model.objects.filter(pk=pk, **{regi_id: group_id, uj_id: None}).update(**{uj_id: cel})
                if szam != 1:
                    raise RuntimeError(f'{model.__name__} id={pk} időközben megváltozott; a mentés visszavonva.')

    return _jelentes(f'{model.__name__}.{uj_mezo}', proba, feltoltendo, hianyzo, elteresek)


def _git_atvezetes(uj_mezo, csoportmodell, proba):
    parok = dict(csoportmodell.objects.values_list('group_id', 'id'))
    feltoltendo, hianyzo = [], []

    with transaction.atomic():
        profilok = Git.objects.select_related('user').prefetch_related('user__groups', uj_mezo)
        for profil in profilok:
            jelenlegi = {csoport.pk for csoport in getattr(profil, uj_mezo).all()}
            for group in profil.user.groups.all():
                if group.pk in parok:
                    cel = parok[group.pk]
                    if cel not in jelenlegi:
                        feltoltendo.append((profil.pk, group.pk, cel))
                elif group.name not in ('tanar', 'adminisztrator'):
                    hianyzo.append(
                        f'Git id={profil.pk}, user id={profil.user_id}, '
                        f'Group id={group.pk}, név={group.name}'
                    )

        if not proba:
            for pk, group_id, cel in feltoltendo:
                profil = Git.objects.filter(pk=pk, user__groups__id=group_id).first()
                if profil is None:
                    raise RuntimeError(f'Git id={pk} időközben megváltozott; a mentés visszavonva.')
                getattr(profil, uj_mezo).add(cel)

    return _jelentes(f'Git.{uj_mezo}', proba, feltoltendo, hianyzo, [])


def tanitasok(proba=True):
    return _fk_atvezetes(Tanit, 'csoport', 'hazicsoport', HaziCsoport, proba)


def kituzesek(proba=True):
    return _fk_atvezetes(Kituzes, 'group', 'hazicsoport', HaziCsoport, proba)


def dolgozatok(proba=True):
    return _fk_atvezetes(Dolgozat, 'osztaly', 'naplocsoport', NaploCsoport, proba)


def lezarasok(proba=True):
    return _fk_atvezetes(Lezaras, 'csoport', 'naplocsoport', NaploCsoport, proba)


def git_hazicsoportok(proba=True):
    return _git_atvezetes('hazicsoport', HaziCsoport, proba)


def git_naplocsoportok(proba=True):
    return _git_atvezetes('naplocsoport', NaploCsoport, proba)


def minden(proba=True):
    if proba:
        print('A próba a jelenlegi adatokat vizsgálja; a létrehozandó csoportok még hiányzóként szerepelnek.')
    return {
        'hianyzo_csoportok': hianyzo_csoportok(proba),
        'tanitasok': tanitasok(proba),
        'kituzesek': kituzesek(proba),
        'dolgozatok': dolgozatok(proba),
        'lezarasok': lezarasok(proba),
        'git_hazicsoportok': git_hazicsoportok(proba),
        'git_naplocsoportok': git_naplocsoportok(proba),
    }
