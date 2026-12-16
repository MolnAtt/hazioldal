from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from datetime import datetime
from urllib.parse import quote, urlsplit
import logging
import re
import local_settings
import requests
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.text import slugify
from github import Auth, Github, GithubException
from APP.seged import dictzip, get_or_error, tagja

from .models import Git, HaziCsoport, Kituzes, Temakor, Feladat, Hf, Mo, Biralat, Mentoral, Egyes, Haladek_kerelem
from django.contrib.auth.models import User, Group

logger = logging.getLogger(__name__)


####################################
## GIT API

@api_view(['POST'])
def create_git_for_all(request):
    if not request.user.is_authenticated or not tagja(request.user, ["adminisztrator"]):
        return Response(status=status.HTTP_403_FORBIDDEN)
    return Response(Git.letrehozasa_mindenkinek_ha_meg_nincs())

@api_view(['POST'])
def update_git(request):
    if not request.user.is_authenticated:
        return Response(status=status.HTTP_403_FORBIDDEN)
    a_user = request.user
    a_user.git.username = request.data['username']
    a_user.git.commithistory = request.data["commithistory"]
    a_user.git.github_token = request.data["githubtoken"]
    a_user.git.save()
    return Response({'title': 'Sikeres frissítés', 'message': 'Fiókbeállítások sikeresen rögzítve'})

####################################
## HF API

def github_szerepkor(token, szervezet, repo, felhasznalo):
    url = 'https://api.github.com/repos/{}/{}/collaborators/{}/permission'.format(
        quote(szervezet, safe=''), quote(repo, safe=''), quote(felhasznalo, safe='')
    )
    valasz = requests.get(
        url,
        headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json'},
        timeout=15,
        allow_redirects=False,
    )
    valasz.raise_for_status()
    if valasz.status_code != 200:
        raise requests.RequestException('Váratlan GitHub-válasz a szerepkör lekérdezésekor.')
    try:
        adatok = valasz.json()
    except ValueError as hiba:
        raise requests.RequestException('A GitHub válasza nem érvényes JSON.') from hiba
    if not isinstance(adatok, dict) or not isinstance(adatok.get('role_name'), str):
        raise requests.RequestException('Hiányzó GitHub-szerepkör a válaszban.')
    return adatok['role_name']


def github_hiba_reszletei(hiba, token):
    reszletek = []
    if isinstance(hiba, GithubException):
        statusz = hiba.status
        adatok = hiba.data
        fejlecek = hiba.headers or {}
    else:
        valasz = hiba.response
        statusz = valasz.status_code if valasz is not None else None
        fejlecek = valasz.headers if valasz is not None else {}
        adatok = None
        if valasz is not None:
            try:
                adatok = valasz.json()
            except ValueError:
                pass
    if statusz is not None:
        reszletek.append(f'HTTP {statusz}')
    if isinstance(adatok, dict):
        if isinstance(adatok.get('message'), str):
            reszletek.append(adatok['message'])
        for elem in adatok.get('errors', []) if isinstance(adatok.get('errors'), list) else []:
            if isinstance(elem, str):
                reszletek.append(elem)
            elif isinstance(elem, dict):
                reszletek.extend(str(elem[kulcs]) for kulcs in ('resource', 'field', 'code', 'message')
                                 if isinstance(elem.get(kulcs), str))
    keres_id = next((ertek for kulcs, ertek in fejlecek.items()
                     if kulcs.lower() == 'x-github-request-id'), None)
    if keres_id:
        reszletek.append(f'GitHub kérésazonosító: {keres_id}')
    if not reszletek:
        reszletek.append(f'{type(hiba).__name__}: {hiba}' if isinstance(hiba, requests.RequestException)
                         else type(hiba).__name__)
    szoveg = '; '.join(str(reszlet) for reszlet in reszletek)
    return szoveg.replace(token, '[TOKEN ELREJTVE]') if token else szoveg


def get_hf(request, hfid:int):
    if not request.user.is_authenticated:
        return (None, Response(status=status.HTTP_403_FORBIDDEN))
    a_hf = Hf.objects.filter(id=hfid).first()

    if a_hf == None:
        return (None, Response(status=status.HTTP_404_NOT_FOUND))

    if not (request.user == a_hf.user or Mentoral.ja(request.user, a_hf.user)):
        return (None, Response(status=status.HTTP_403_FORBIDDEN))
    return (a_hf, None)


@api_view(['GET'])
def read_hf(request, hfid:int):
    (a_hf, error) = get_hf(request, hfid)
    if error != None:
        return error
    return Response({
        'id': a_hf.id,
        'url': a_hf.url,
        })


@api_view(['POST'])
def update_hf(request, hfid):
    (a_hf, error) = get_hf(request, hfid)
    
    if error != None:
        return error
    
    if request.user != a_hf.user:
        return Response(status=status.HTTP_403_FORBIDDEN)    

    a_hf.url = request.data['url']
    a_hf.save()

    a_hf.update_allapot()

    request.user.git.update_counts_mentoralt_miatt()


    return Response(f'a {hfid} id-jű repo url-je módosítva erre: {a_hf.url}')

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def update_all_hf(request):
    if not tagja(request.user, ["adminisztrator"]):
        return Response(status=status.HTTP_403_FORBIDDEN)
    hfek = Hf.objects.all()
    hibadb = 0
    hibalista = ''
    for a_hf in hfek:
        elozo_allapot = a_hf.allapot
        a_hf.update_allapot()
        uj_allapot = a_hf.allapot
        if elozo_allapot == uj_allapot:
            hibadb+=1
            hibalista += f'\nA hf.id={a_hf.id} : {elozo_allapot} --> {uj_allapot}'
    
    if hibadb == 0:
        return Response(f'nem volt hiba')
    else:
        return Response(f'összesen {hibadb} db hiba volt, mégpedig a következőknél: ' + hibalista)


####################################
## MO API

@api_view(['POST'])
def create_mo(request, hfid):
    a_hf = Hf.objects.filter(id=hfid).first()

    if a_hf == None:
        return Response(status=status.HTTP_404_NOT_FOUND)

    if request.user != a_hf.user:
        return Response(status=status.HTTP_403_FORBIDDEN)

    a_mo = Mo.objects.get_or_create(
        hf = a_hf, 
        szoveg = request.data['szoveg']
        )
    # print("létrejött a mo" if a_mo[1] else "nem jött létre a mo mert már van ilyen ehhez a repohoz ilyen szoveggel")

    a_hf.update_allapot()
    request.user.git.update_counts_mentoralt_miatt()

    
    return Response({'moid':a_mo[0].id,'created':a_mo[1]})


####################################
## BIRALAT API

@api_view(['POST'])
def create_biralat(request, hfid):
    a_hf = Hf.objects.filter(id=hfid).first()

    if a_hf == None:
        return Response(status=status.HTTP_404_NOT_FOUND)

    if not Mentoral.ja(request.user, a_hf.user):
        # print(f"ennek a usernek ({request.user}) nincs is jogosultsága bírálatot feltölteni, mert nem mentora a repo ({a_hf}) tulajdonosának, aki {a_hf.hf.user}.")
        return Response(status=status.HTTP_403_FORBIDDEN)
    a_mo = a_hf.utolso_megoldasa()
    a_biralat = Biralat.objects.get_or_create(
        mo = a_mo, 
        mentor = request.user, 
        szoveg = request.data['szoveg'], 
        itelet = request.data['itelet'], 
        kozossegi_szolgalati_percek = -1,
        )
    # print("létrejött a biralat" if a_biralat[1] else "nem jött létre a biralat mert már van ilyen ehhez a repohoz ilyen szoveggel")

    a_hf.update_allapot()
    request.user.git.update_counts_mentor_miatt()

    return Response({'biralatid':a_biralat[0].id,'created':a_biralat[1]})

@api_view(['DELETE'])
def delete_biralat(request, biralatid):
    a_biralat = Biralat.objects.filter(id=biralatid).first()

    if a_biralat == None:
        return Response(status=status.HTTP_404_NOT_FOUND)

    if a_biralat.mentor != request.user:
        # print(f"ennek a usernek ({request.user}) nincs is jogosultsága ezt a bírálatot ({a_biralat}) törölni, mert ez nem az övé.")
        return Response(status=status.HTTP_403_FORBIDDEN)
    
    a_biralat.delete()
    
    a_biralat.mo.hf.update_allapot()
    request.user.git.update_counts_mentor_miatt()

    return Response('ez bizony törölve lett')




#####################################
### USER API

@api_view(['POST'])
def create_users(request):
    if not request.user.groups.filter(name='adminisztrator').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)

    mezonevek = ['username', 'email', 'password', 'last_name', 'first_name', 'group']

    melyikhianyzik, mezonev_jo_e = mezonev_check(request.data['szoveg'], mezonevek)

    if mezonev_jo_e:
        rekordok = dictzip(request.data['szoveg'])

        db = 0
        for rekord in rekordok:
            a_user, user_created = get_or_create_user(rekord)
            if user_created:
                db += 1
            a_group, _ = Group.objects.get_or_create(name = rekord['group'])
            a_user.groups.add(a_group)
        uzenet = f'{db} db új user létrehozva a {len(rekordok)} db rekordból.'
    else:
        uzenet=f"Sajnos hiányoznak a tabulátorral elválasztott mezőnevek, mégpedig a következők:"
        for mezonev in melyikhianyzik:
            uzenet += mezonev+" "
    print(uzenet)
    return Response(uzenet)


def get_or_create_user(rekord):
    a_user = User.objects.filter(username=rekord['username']).first()
    if a_user != None:
        return (a_user, False)
    a_user = User.objects.create_user(  username = rekord['username'],
                                        email = rekord['email'],
                                        password = rekord['password'],
                                        last_name = rekord['last_name'],
                                        first_name = rekord['first_name'],
                                        )
    return (a_user, True)

def mezonev_check(s, mezonevek):
    st = s.split('\n')
    t = st[0].split('\t')
    melyikhianyzik = []
    
    for mezonev in mezonevek:
        if mezonev not in t:
            melyikhianyzik.append(mezonev)
    
    return (melyikhianyzik, len(melyikhianyzik)==0)

    
    
    

@api_view(['POST'])
def update_activity(request):
    if not request.user.groups.filter(name='adminisztrator').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)

    db = 0
    nem_adminisztratorok = [ u for u in User.objects.all() if not u.groups.filter(name='adminisztrator').exists()]
    for user in nem_adminisztratorok:
        if  user.is_active != request.data['active']:
            user.is_active = request.data['active']
            user.save()
            db += 1
    akt = "akt" if request.data['active'] else "passz"
    n = len(nem_adminisztratorok)
    uzenet = f'{db} db nem adminisztrátor user lett {akt}iválva a(z) {n} db ilyen userből.\n(Tehát {n-db} db user már korábban is {akt}ív volt.)'
    print(uzenet)
    return Response(uzenet)

#####################################
### AMNESZTIA API

@api_view(['POST'])
def amnesztia(request):
    if not request.user.groups.filter(name='adminisztrator').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)

    mitortent = [0, 0, 0, 0] # nincsrepo, nincsmo, nincsbiralat, mindenok
    a_datetime = datetime.now()
    for hf in Hf.objects.all():
        melyik = hf.amnesztia_lezar(a_datetime, request.user)
        mitortent[melyik]+=1
    
    uzenet = f'{mitortent[0]} db házinak nem volt repoja, {mitortent[1]} hazinak nem volt megoldasa, {mitortent[2]} hazinak nem volt biralata, {mitortent[3]} hazi rendben volt.'
    print(uzenet)
    return Response(uzenet)        



#####################################
### MENTORAL API

@api_view(['GET'])
def read_mentoral(request, mit):
    if not request.user.is_authenticated:
        return Response(status=status.HTTP_403_FORBIDDEN)
    if mit == 'username':
        a_user_mentorai = "\n".join([ user.git.username for user in Mentoral.oi(request.user)])
    elif mit == 'email':
        a_user_mentorai = "\n".join([ user.email for user in Mentoral.oi(request.user)])
    else:
        return Response(status=status.HTTP_404_NOT_FOUND)
    # print(f'a {request.user} lekérdezte a mentorainak email-címeit, akik: {a_user_mentorai}, {Mentoral.oi(request.user)}')
    return Response(a_user_mentorai)

@api_view(['POST'])
def create_mentoral_tsv(request):
    if not request.user.is_authenticated:
        return Response(status=status.HTTP_403_FORBIDDEN)
    if not request.user.groups.filter(name='adminisztrator').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
    
    mezonevek = ['mentor', 'mentoree']

    melyikhianyzik, mezonev_jo_e = mezonev_check(request.data['szoveg'], mezonevek)

    if mezonev_jo_e:
        rekordok = dictzip(request.data['szoveg'])
        db = 0
        for rekord in rekordok:
            a_mentor = User.objects.get(username=rekord['mentor'])
            a_mentoree = User.objects.get(username=rekord['mentoree'])
            _, mentoralt_created = Mentoral.objects.get_or_create(mentor=a_mentor, mentoree=a_mentoree)
            if mentoralt_created:
                db += 1
        uzenet = f'{db} db új mentorkapcsolás létrehozva a {len(rekordok)} db rekordból.'
    else:
        uzenet=f"Sajnos hiányoznak a tabulátorral elválasztott mezőnevek, mégpedig a következők:"
        for mezonev in melyikhianyzik:
            uzenet += mezonev+" "
    print(uzenet)
    return Response(uzenet)

@api_view(['POST'])
def create_mentoral_tanar(request):
    if not request.user.is_authenticated:
        return Response(status=status.HTTP_403_FORBIDDEN)
    if not request.user.groups.filter(name = 'tanar').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
    a_csoport_diakjai = filter(lambda user: tagja(user, [request.data['csoport']]), User.objects.all())
    db = 0
    for a_user in a_csoport_diakjai:
        _, created = Mentoral.objects.get_or_create(mentor = request.user, mentoree = a_user)
        if created:
            db += 1
    uzenet = f'{request.user} (tanár) beállította magát a {request.data["csoport"]} csoport mindegyikét mentoráltként, és így {db} db új mentorkapcsolat jött létre.'
    print(uzenet)
    return Response(uzenet)

#####################################
### FELADAT API

def get_temakor(request, temaid:int):
    a_temakor = Temakor.objects.filter(id=temaid).first()
    if a_temakor == None:
        print(f"ezt a témát kérték le, de ilyen nincs: {a_temakor}, ezért kap egy 404-et")
        return (None, Response(status=status.HTTP_404_NOT_FOUND))
    return (a_temakor, None)

@api_view(['GET'])
def read_tema_feladatai(request, temaid:int):
    (a_temakor, error) = get_temakor(request, temaid)
    if error != None:
        return error    
    return Response([ {'nev': f.nev, 'id': f.id} for f in a_temakor.feladat_set.all()])


#####################################
### ADMINISZTRACIO API

@api_view(['POST'])
def change_kozpercek(request):
    if not request.user.groups.filter(name='adminisztrator').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
    print("debug", request.data)
    biralat = Biralat.objects.filter(id=request.data['biralatid']).first()
    if biralat == None:
        return Response(status=status.HTTP_404_NOT_FOUND)
    biralat.kozossegi_szolgalati_percek = request.data['kozpercek']
    biralat.save()
    return Response(f'A bírálat közösségi szolgálati percei megváltoztak erre: {biralat.kozossegi_szolgalati_percek}')

@api_view(['POST'])
def resetnullas(request):
    if not request.user.groups.filter(name='adminisztrator').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
    db = 0
    for biralat in Biralat.objects.all():
        if biralat.kozossegi_szolgalati_percek == 0:
            db += 1
            biralat.kozossegi_szolgalati_percek = -1
            biralat.save()
    return Response(f'{db} db 0 perces bírálat közösségi szolgálati percei visszaállítva -1-re')

#####################################
### KITUZES API

@api_view(['POST'])
def create_feladat(request):
    if not request.user.groups.filter(name='tanar').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
    a_temakor, error = get_or_error(Temakor, request.data['temaid'])
    if error!=None: 
        return error

    a_feladat, created = Feladat.objects.get_or_create(nev = request.data['nev'], url=request.data['url'])
    if created:
        a_feladat.temai.set([request.data['temaid']])
        uzenet = f'új feladat lett létrehozva: {a_feladat} (ID: {a_feladat.id})'
    else:
        uzenet = f'ez a feladat már létezett korábban is: {a_feladat} (ID: {a_feladat.id})'
    return Response(uzenet)

@api_view(['POST'])
def create_temakor(request):
    if not request.user.groups.filter(name='tanar').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
    a_temakor, created = Temakor.objects.get_or_create(nev = request.data['nev'], sorrend=request.data['sorrend'])
    if created:
        uzenet = f'új témakör lett létrehozva: {a_temakor}'
    else:
        uzenet = f'ez a témakör már létezett korábban is: {a_temakor}'
    return Response(uzenet)

@api_view(['POST'])
def create_kituzes(request):
    if not request.user.groups.filter(name='tanar').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
            
    a_csoport, error = get_or_error(Group, request.data['csoportid'])
    if error!=None: 
        return error

    a_feladat, error = get_or_error(Feladat, request.data['feladatid'])
    if error!=None: 
        return error

    # a kitűzés létrehozása
    datum = request.data['hatarido'].split('-')
    a_hatarido = datetime(int(datum[0]), int(datum[1]), int(datum[2]))

    a_kituzes, created = Kituzes.objects.get_or_create(tanar=request.user, 
                                                       group=a_csoport,
                                                       hatarido=a_hatarido, 
                                                       feladat=a_feladat)
    uzenet = ""
    if created:
        uzenet += f'új kitűzés lett létrehozva: {a_kituzes}'
    else:
        uzenet += f'ez a kitűzés már létezett korábban is: {a_kituzes}'
    

    # feladatok létrehozása
    
    db = 0
    for a_user in User.objects.filter(groups__name=a_csoport.name):
        a_hf, created = Hf.objects.get_or_create(kituzes=a_kituzes, user=a_user, hatarido=a_hatarido)
        if created:
            db += 1
        a_hf.update_allapot()
        a_hf.user.git.update_counts_mentoralt_miatt()
        
    uzenet += f" és a feladatok mindenki számára létre lettek hozva ({db} db)"
    return Response(uzenet)


@api_view(['POST'])
def create_szervezeti_kituzes(request):
    if not request.user.is_authenticated or not tagja(request.user, ['tanar']):
        return Response({'uzenet': 'Nincs jogosultságod a kitűzéshez.'}, status=status.HTTP_403_FORBIDDEN)

    try:
        csoport_id = int(request.data.get('csoportid', ''))
        feladat_id = int(request.data.get('feladatid', ''))
        hatarido = parse_date(request.data.get('hatarido', ''))
    except (TypeError, ValueError):
        hatarido = None
    if not hatarido:
        return Response({'uzenet': 'Válassz érvényes csoportot, feladatot és határidőt.'}, status=400)
    csoport = Group.objects.filter(pk=csoport_id).first()
    feladat = Feladat.objects.filter(pk=feladat_id).first()
    if not csoport or not feladat:
        return Response({'uzenet': 'A csoport vagy a feladat nem található.'}, status=400)

    token = getattr(local_settings, 'GITHUB_TOKEN', None)
    szervezet_neve = getattr(local_settings, 'GITHUB_ORGANISATION', None)
    if not token or not szervezet_neve:
        return Response({'uzenet': 'A GitHub szervezeti beállítások hiányoznak.'}, status=503)

    hazicsoport = HaziCsoport.objects.filter(group=csoport).first()
    if not hazicsoport:
        return Response({'uzenet': 'A kiválasztott csoporthoz nem tartozik házicsoport.'}, status=400)
    evfolyam = hazicsoport.evfolyam
    szekcio = slugify(hazicsoport.szekcio)
    if evfolyam is None or not szekcio or not feladat.slug:
        return Response({'uzenet': 'A házicsoportnak érvényes évfolyamra és szekcióra, a feladatnak slugra van szüksége.'}, status=400)
    csoport_slug = f'{evfolyam}{szekcio}'

    diakok = list(User.objects.filter(groups=csoport).select_related('git').order_by('pk'))
    if not diakok:
        return Response({'uzenet': 'A csoportnak nincsenek tagjai.'}, status=400)

    tervek = []
    reponevek = set()
    github_fiokok = set()
    hibak = []
    for diak in diakok:
        profil = getattr(diak, 'git', None)
        mentorok = list(User.objects.filter(mentor__mentoree=diak).select_related('git').distinct())
        szemelyek = [diak, *mentorok]
        jogosultak = {}
        for szemely in szemelyek:
            git = getattr(szemely, 'git', None)
            nev = git.username.strip() if git and git.username else ''
            if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?', nev) or '--' in nev:
                hibak.append(f'{szemely.get_full_name() or szemely.username}: hiányzó vagy hibás GitHub-felhasználónév.')
                continue
            kulcs = nev.lower()
            if kulcs not in jogosultak:
                jogosultak[kulcs] = (nev, 'push' if szemely == diak else 'pull')
        repo_nev = f'{csoport_slug}-{feladat.slug}-{profil.slug}' if profil and profil.slug else ''
        if not repo_nev or len(repo_nev) > 100 or not re.fullmatch(r'[A-Za-z0-9_.-]+', repo_nev):
            hibak.append(f'{diak.get_full_name() or diak.username}: hiányzó slug vagy érvénytelen repónév.')
        elif repo_nev.lower() in reponevek:
            hibak.append(f'{repo_nev}: több diákhoz ugyanaz a repónév tartozna.')
        else:
            reponevek.add(repo_nev.lower())
        if profil and profil.username:
            fiok = profil.username.strip().lower()
            if fiok in github_fiokok:
                hibak.append(f'{profil.username}: több diákhoz ugyanaz a GitHub-fiók tartozik.')
            github_fiokok.add(fiok)
        tervek.append((diak, repo_nev, jogosultak))
    if hibak:
        return Response({'uzenet': 'A kitűzés nem indult el:\n' + '\n'.join(hibak)}, status=400)

    if request.data.get('elokeszites') is True:
        return Response({'diakok': [{'id': diak.pk, 'nev': diak.get_full_name() or diak.username} for diak, _, _ in tervek]})
    try:
        diak_id = int(request.data.get('diakid', ''))
    except (TypeError, ValueError):
        return Response({'uzenet': 'Érvénytelen tanuló.'}, status=400)
    tervek = [terv for terv in tervek if terv[0].pk == diak_id]
    if not tervek:
        return Response({'uzenet': 'A tanuló nem tagja a kiválasztott csoportnak.'}, status=400)

    try:
        github = Github(auth=Auth.Token(token))
        szervezet = github.get_organization(szervezet_neve)
    except (GithubException, requests.RequestException) as hiba:
        logger.exception('A GitHub-szervezet nem érhető el')
        return Response({'uzenet': 'A GitHub-szervezet nem érhető el: ' + github_hiba_reszletei(hiba, token)}, status=502)

    hatarido = datetime.combine(hatarido, datetime.min.time())
    if settings.USE_TZ:
        hatarido = timezone.make_aware(hatarido)
    kituzes, _ = Kituzes.objects.get_or_create(tanar=request.user, group=csoport, hatarido=hatarido, feladat=feladat)
    eredmenyek = []
    for diak, repo_nev, jogosultak in tervek:
        nev = diak.get_full_name() or diak.username
        muvelet = 'repó lekérése'
        try:
            meglevo_hf = Hf.objects.filter(kituzes=kituzes, user=diak, hatarido=hatarido).first()
            if meglevo_hf and meglevo_hf.url != 'https://github.com/':
                url = urlsplit(meglevo_hf.url)
                reszek = url.path.strip('/').split('/')
                if (url.scheme != 'https' or url.netloc.lower() != 'github.com'
                        or url.query or url.fragment or len(reszek) != 2
                        or reszek[0].lower() != szervezet_neve.lower()
                        or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', reszek[1])):
                    eredmenyek.append(f'{nev}: a meglévő házihoz másik vagy érvénytelen repó tartozik: {meglevo_hf.url}; nem módosult.')
                    continue
                repo_nev = reszek[1]
            try:
                repo = szervezet.get_repo(repo_nev)
                repo_allapot = 'meglévő privát repó'
            except GithubException as hiba:
                if hiba.status != 404:
                    raise
                muvelet = 'repó létrehozása'
                repo = szervezet.create_repo(repo_nev, private=True)
                repo_allapot = 'új privát repó létrehozva'
            muvelet = 'repó adatainak lekérése'
            if not repo.private:
                eredmenyek.append(f'{nev}: a {repo_nev} repó nem privát, ezért kimaradt.')
                continue
            if Hf.objects.filter(url__iexact=repo.html_url).exclude(user=diak).exists():
                eredmenyek.append(f'{nev}: a {repo_nev} repó már másik diákhoz tartozik, ezért kimaradt.')
                continue
            hf, _ = Hf.objects.get_or_create(kituzes=kituzes, user=diak, hatarido=hatarido)
            hf.url = repo.html_url
            hf.update_allapot()
            fuggo = []
            hibas = []
            ellenorzes_hibas = []
            tobb_jog = []
            kevesebb_jog = []
            sikeres = []
            for felhasznalonev, jog in jogosultak.values():
                try:
                    meghivo = repo.add_to_collaborators(felhasznalonev, permission=jog)
                except (GithubException, requests.RequestException) as hiba:
                    logger.exception('GitHub-hozzáférés kiosztása sikertelen: %s / %s', repo_nev, felhasznalonev)
                    hibas.append(f'{felhasznalonev} ({jog}): {github_hiba_reszletei(hiba, token)}')
                    continue
                if meghivo is not None:
                    fuggo.append(f'{felhasznalonev} ({jog})')
                else:
                    try:
                        tenyleges_jog = repo.get_collaborator_permission(felhasznalonev)
                        if jog == 'pull' and tenyleges_jog == 'read':
                            szerepkor = github_szerepkor(token, szervezet_neve, repo_nev, felhasznalonev)
                        else:
                            szerepkor = tenyleges_jog
                    except (GithubException, requests.RequestException) as hiba:
                        logger.exception('GitHub-jogosultság ellenőrzése sikertelen: %s / %s', repo_nev, felhasznalonev)
                        ellenorzes_hibas.append(f'{felhasznalonev}: {github_hiba_reszletei(hiba, token)}')
                        continue
                    if tenyleges_jog == 'none':
                        fuggo.append(f'{felhasznalonev} ({jog})')
                    elif jog == 'pull' and szerepkor != 'read':
                        tobb_jog.append(f'{felhasznalonev} ({szerepkor})')
                    elif jog == 'push' and tenyleges_jog not in ('write', 'admin'):
                        kevesebb_jog.append(f'{felhasznalonev} (kért: {jog}, tényleges: {szerepkor})')
                    else:
                        sikeres.append(f'{felhasznalonev} (kért: {jog}, tényleges: {szerepkor})')
            reszletek = []
            if sikeres:
                reszletek.append('hozzáférés ellenőrizve: ' + ', '.join(sikeres))
            if fuggo:
                reszletek.append('meghívó elfogadására vár: ' + ', '.join(fuggo))
            if hibas:
                reszletek.append('hozzáférés kiosztása sikertelen: ' + ', '.join(hibas))
            if ellenorzes_hibas:
                reszletek.append('jogosultság ellenőrzése sikertelen: ' + ', '.join(ellenorzes_hibas))
            if tobb_jog:
                reszletek.append('az olvasásinál magasabb tényleges jogosultság: ' + ', '.join(tobb_jog))
            if kevesebb_jog:
                reszletek.append('a kértnél alacsonyabb tényleges jogosultság: ' + ', '.join(kevesebb_jog))
            try:
                diak.git.update_counts_mentoralt_miatt()
            except Git.DoesNotExist:
                logger.exception('A házifeladat-számlálók frissítése sikertelen: %s', diak.pk)
                reszletek.append('a számlálók frissítése sikertelen: hiányzó Git-profil')
            eredmenyek.append(f'{nev}: {repo.html_url} ({repo_allapot})\n' + '\n'.join(reszletek))
        except (GithubException, requests.RequestException) as hiba:
            logger.exception('GitHub-repó létrehozása vagy lekérése sikertelen: %s', repo_nev)
            eredmenyek.append(f'{nev}: {repo_nev}: {muvelet} sikertelen: {github_hiba_reszletei(hiba, token)}')
    return Response({'uzenet': 'Szervezeti kitűzés eredménye:\n' + '\n'.join(eredmenyek)})

#####################################
### EGYESEK API

# def get_temakor(request, temaid:int):
#     a_temakor = Temakor.objects.filter(id=temaid).first()
#     if a_temakor == None:
#         print(f"ezt a témát kérték le, de ilyen nincs: {a_temakor}, ezért kap egy 404-et")
#         return (None, Response(status=status.HTTP_404_NOT_FOUND))
#     return (a_temakor, None)

@api_view(['GET'])
def egyesek_mennyilenne(request, csoportnev):
    if not request.user.is_authenticated:
        return Response(status=status.HTTP_403_FORBIDDEN)
    if not request.user.groups.filter(name = 'tanar').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
    a_csoport = Group.objects.filter(name=csoportnev).first()
    if a_csoport == None:
        return Response({'szoveg': f'Valami rossz, mert ilyen csoportnév, hogy "{csoportnev}", nincsen.'})
    return Response({'szoveg': Egyes.ek_elozetes_felmerese(a_csoport.hazicsoport)})

    # let url = `${window.location.origin}/${hazioldalurl()}/api/get/egyes/${csoport}/mennyilenne/${hfid()}/`;

honapnapformat = 'M. d.'

@api_view(['POST'])
def egyesek_rogzitese(request, csoportnev):
    if not request.user.is_authenticated:
        return Response(status=status.HTTP_403_FORBIDDEN)
    if not request.user.groups.filter(name = 'tanar').exists():
        return Response(status=status.HTTP_403_FORBIDDEN)
    a_csoport = Group.objects.filter(name=csoportnev).first()
    if a_csoport == None:
        return Response({'szoveg': f'Valami rossz, mert ilyen csoportnév, hogy "{csoportnev}", nincsen.'})
    egyest_kapott_hazik = Egyes.ek_kiosztasa(a_csoport.hazicsoport)
    return Response({'szoveg': f'{Egyes.kiosztas_visszajelzes(egyest_kapott_hazik)}'})

# Haladek Kérelem feladás API

@api_view(['GET'])
def feladatok_frissitese(request, mentoralt_id):
    if not request.user.is_authenticated:
        return Response(status=status.HTTP_403_FORBIDDEN)
    
    mentoralt = User.objects.filter(id=mentoralt_id).first()
    if mentoralt == None:
        return Response(status=status.HTTP_404_NOT_FOUND)

    if not Mentoral.ja(request.user, mentoralt):
        return Response(status=status.HTTP_403_FORBIDDEN)
    
    mentor_biralatai = Biralat.objects.filter(mentor=request.user)
    
    results = [
        {'nev': biralat.mo.hf.kituzes.feladat.nev,
         'id': biralat.mo.hf.kituzes.feladat.id}     
                for biralat in mentor_biralatai if biralat.mo.hf.user== mentoralt]

    return Response(results)

@api_view(['GET'])
def biralatok_frissitese(request, mentoralt_id, feladat_id):
    if not request.user.is_authenticated:
        return Response(status=status.HTTP_403_FORBIDDEN)
    
    mentoralt = User.objects.filter(id=mentoralt_id).first()
    if mentoralt == None:
        return Response(status=status.HTTP_404_NOT_FOUND)

    if not Mentoral.ja(request.user, mentoralt):
        return Response(status=status.HTTP_403_FORBIDDEN)

    mentor_biralatai = Biralat.objects.filter(mentor=request.user)
    
    mentoralt_feladatainak_biralatai = [biralat for biralat in mentor_biralatai if biralat.mo.hf.user== mentoralt]

    results = [
        {'nev': biralat.szoveg[:30]+'...' if len(biralat.szoveg) > 30 else biralat.szoveg,
         'id': biralat.id}     
                for biralat in mentor_biralatai if biralat.mo.hf.user == mentoralt and biralat.mo.hf.kituzes.feladat.id == feladat_id]

    return Response(results)