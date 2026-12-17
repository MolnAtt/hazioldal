import re
from urllib.parse import unquote, urlsplit

import local_settings
import requests
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.auth.models import User
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import render
from github import Auth, Github, GithubException

from .models import Git, Hf
from .views_api import github_hiba_reszletei


def repo_nev(url, szervezet, csak_pontos=True):
    if url == 'https://github.com/':
        return None
    try:
        parsed = urlsplit(url)
    except ValueError as hiba:
        raise ValueError('Érvénytelen repó URL.') from hiba
    reszek = unquote(parsed.path).strip('/').split('/')
    if (parsed.scheme not in (('https',) if csak_pontos else ('https', 'http'))
            or parsed.netloc.lower() not in (('github.com',) if csak_pontos else ('github.com', 'www.github.com'))
            or (csak_pontos and (parsed.query or parsed.fragment))
            or (len(reszek) != 2 if csak_pontos else len(reszek) < 2)
            or reszek[0].lower() != szervezet.lower()
            or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', reszek[1])):
        raise ValueError('Nem a beállított szervezethez tartozó vagy érvénytelen repó URL.')
    nev = reszek[1][:-4] if reszek[1].lower().endswith('.git') else reszek[1]
    if not nev:
        raise ValueError('Érvénytelen repó URL.')
    return nev


@admin.action(description='Szervezeti törlés', permissions=['delete'])
def szervezeti_torles(modeladmin, request, queryset):
    if request.POST.get('megerosit'):
        with transaction.atomic():
            return _szervezeti_torles(modeladmin, request, queryset, zarolas=True)
    return _szervezeti_torles(modeladmin, request, queryset, zarolas=False)


def _szervezeti_torles(modeladmin, request, queryset, zarolas):
    if not modeladmin.has_delete_permission(request):
        raise PermissionDenied
    token = getattr(local_settings, 'GITHUB_TOKEN', None)
    szervezet_neve = getattr(local_settings, 'GITHUB_ORGANISATION', None)
    if not szervezet_neve:
        modeladmin.message_user(request, 'Hiányoznak a GitHub szervezeti beállítások.', messages.ERROR)
        return

    if zarolas:
        queryset = queryset.select_for_update()
    kituzesek = list(queryset.order_by('pk'))
    hazik = Hf.objects.filter(kituzes__in=kituzesek).order_by('pk')
    if zarolas:
        hazik = hazik.select_for_update()
    hfidok = [list(sor) for sor in hazik.values_list('pk', 'kituzes_id', 'url')]
    snapshot = {'kituzesek': [k.pk for k in kituzesek], 'hazik': hfidok, 'szervezet': szervezet_neve}
    deleted_objects, model_count, perms_needed, protected = modeladmin.get_deleted_objects(queryset, request)
    if perms_needed or protected:
        modeladmin.message_user(request, 'Nincs jogosultság minden kapcsolódó adat törléséhez, vagy védett adat akadályozza.', messages.ERROR)
        return
    snapshot['torlendo'] = deleted_objects
    snapshot['darabszamok'] = [list(sor) for sor in sorted(model_count.items())]
    if request.POST.get('megerosit'):
        try:
            eredeti = signing.loads(request.POST.get('snapshot', ''), salt='szervezeti-torles', max_age=1800)
        except signing.BadSignature:
            modeladmin.message_user(request, 'A megerősítés érvénytelen vagy lejárt; indítsd újra a műveletet.', messages.ERROR)
            return
        if snapshot != eredeti:
            modeladmin.message_user(request, 'A kijelölés vagy a házik adatai megváltoztak; indítsd újra a műveletet.', messages.ERROR)
            return

    hibak = []
    repok = {}
    for hf_id, kituzes_id, url in hfidok:
        try:
            nev = repo_nev(url, szervezet_neve)
        except ValueError as hiba:
            hibak.append(f'Házi #{hf_id}: {hiba} ({url})')
            continue
        if nev:
            if nev.lower() in repok:
                hibak.append(f'A(z) {nev} repó több kijelölt házihoz tartozik.')
            else:
                repok[nev.lower()] = (nev, kituzes_id)
    for hf_id, url in Hf.objects.exclude(pk__in=[sor[0] for sor in hfidok]).values_list('pk', 'url').iterator():
        try:
            nev = repo_nev(url, szervezet_neve, csak_pontos=False)
        except ValueError:
            continue
        if nev and nev.lower() in repok:
            hibak.append(f'A(z) {nev} repót a nem kijelölt #{hf_id} házi is használja.')
    if hibak:
        for hiba in hibak:
            modeladmin.message_user(request, hiba, messages.ERROR)
        return
    if repok and not token:
        modeladmin.message_user(request, 'Hiányzik a GitHub-token.', messages.ERROR)
        return

    if not request.POST.get('megerosit'):
        return render(request, 'admin/szervezeti_torles.html', {
            **modeladmin.admin_site.each_context(request),
            'title': 'Szervezeti törlés megerősítése',
            'opts': modeladmin.model._meta,
            'kituzesek': kituzesek,
            'repok': [nev for nev, _ in repok.values()],
            'szervezet': szervezet_neve,
            'deleted_objects': deleted_objects,
            'model_count': dict(model_count).items(),
            'snapshot': signing.dumps(snapshot, salt='szervezeti-torles'),
            'action_checkbox_name': ACTION_CHECKBOX_NAME,
        })

    szervezet = None
    if repok:
        try:
            szervezet = Github(auth=Auth.Token(token)).get_organization(szervezet_neve)
        except (GithubException, requests.RequestException) as hiba:
            modeladmin.message_user(request, 'GitHub-szervezet lekérése sikertelen: ' + github_hiba_reszletei(hiba, token), messages.ERROR)
            return
    for kituzes in kituzesek:
        sikeres = True
        for nev, kituzes_id in repok.values():
            if kituzes_id != kituzes.pk:
                continue
            try:
                repo = szervezet.get_repo(nev)
                if repo.full_name.lower() != f'{szervezet_neve}/{nev}'.lower() or not repo.private:
                    modeladmin.message_user(request, f'{nev}: a repó átirányított vagy nem privát; a kitűzés megmaradt.', messages.ERROR)
                    sikeres = False
                    break
                repo.delete()
            except GithubException as hiba:
                if hiba.status == 404:
                    modeladmin.message_user(request, f'{nev}: GitHub 404; a repót töröltnek tekintjük.', messages.WARNING)
                    continue
                modeladmin.message_user(request, f'{nev}: GitHub-törlés sikertelen: {github_hiba_reszletei(hiba, token)}', messages.ERROR)
                sikeres = False
                break
            except requests.RequestException as hiba:
                modeladmin.message_user(request, f'{nev}: GitHub-törlés sikertelen: {github_hiba_reszletei(hiba, token)}', messages.ERROR)
                sikeres = False
                break
        if not sikeres:
            modeladmin.message_user(request, f'{kituzes}: a kitűzés és házijai megmaradtak; a már törölt repók nem állnak helyre.', messages.WARNING)
            continue
        users = list(User.objects.filter(hf__kituzes=kituzes).distinct())
        with transaction.atomic():
            modeladmin.log_deletion(request, kituzes, str(kituzes))
            kituzes.delete()
        for user in users:
            try:
                user.git.update_counts_mentoralt_miatt()
            except Git.DoesNotExist:
                modeladmin.message_user(request, f'{user}: a számlálók frissítése sikertelen: hiányzó Git-profil.', messages.WARNING)
        modeladmin.message_user(request, 'A kitűzés, kapcsolódó adatai és szervezeti repói törölve.', messages.SUCCESS)
