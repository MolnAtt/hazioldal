from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import Model
from django.forms import modelform_factory
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from github import GithubException
from PIL import Image
from rest_framework.test import APIRequestFactory, force_authenticate

from APP.models import AIModel, Biralat, Feladat, Git, HaziCsoport, Hf, Kampany, Kituzes, Mentoral, Mo, Nyelv
from APP.templatetags.repofilterek import markdown
from APP.views import feladat_slugok, kezdolap, kozossegi_szolgalat_user, ujhf
from APP.views_api import create_szervezeti_kituzes


class GitSlugTests(SimpleTestCase):
    @patch.object(Model, 'save')
    def test_uj_profil_nevebol_keszult_slug(self, save):
        git = Git(user=User(last_name='Nagy', first_name='Ágnes'))
        git.save()
        self.assertEqual(git.slug, 'nagy-agnes')

    @patch.object(Model, 'save')
    def test_megadott_slug_megmarad(self, save):
        git = Git(user=User(last_name='Nagy', first_name='Ágnes'), slug='egyedi')
        git.save()
        self.assertEqual(git.slug, 'egyedi')

    @patch.object(Model, 'save')
    def test_meglevo_profil_slugja_nem_valtozik_a_nev_modositasa_utan(self, save):
        git = Git(user=User(last_name='Kis', first_name='Ágnes'), slug='nagy-agnes')
        git._state.adding = False
        git.save()
        self.assertEqual(git.slug, 'nagy-agnes')


class KezdolapTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='diak')
        self.request = RequestFactory().get('/')
        self.request.user = self.user

    @patch('APP.views.render', return_value=HttpResponse())
    def test_git_profil_nelkul_nincs_hazi_kartya(self, render):
        kezdolap(self.request)
        feliratok = [kartya['felirat'] for kartya in render.call_args.args[2]['kartyak']]
        self.assertNotIn('Házi feladatok', feliratok)
        self.assertIn('Napló', feliratok)
        self.assertIn('Közösségi szolgálat', feliratok)

    @patch('APP.views.render', return_value=HttpResponse())
    def test_git_profillal_van_hazi_kartya(self, render):
        Git.objects.create(user=self.user, username='diak', email='', platform='')
        kezdolap(self.request)
        feliratok = [kartya['felirat'] for kartya in render.call_args.args[2]['kartyak']]
        self.assertIn('Házi feladatok', feliratok)

    @patch('APP.views.render', return_value=HttpResponse())
    def test_kampany_kartya_csak_adminisztratornak_jelenik_meg(self, render):
        kezdolap(self.request)
        self.assertNotIn('Kampányok', [kartya['felirat'] for kartya in render.call_args.args[2]['kartyak']])
        self.user.groups.add(Group.objects.create(name='adminisztrator'))
        kezdolap(self.request)
        kartya = next(k for k in render.call_args.args[2]['kartyak'] if k['felirat'] == 'Kampányok')
        self.assertEqual(kartya['link'], reverse('kampanyok'))


class KampanyTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin')
        self.admin.groups.add(Group.objects.create(name='adminisztrator'))
        self.kampany = Kampany.objects.create(nev='Kezdő kampány', slug='kezdo', graphviz='', svg='<svg></svg>')
        self.client.force_login(self.admin)

    def test_lista_es_reszletek_sluggal(self):
        response = self.client.get(reverse('kampanyok'))
        self.assertContains(response, 'Kezdő kampány')
        self.assertContains(response, reverse('kampany', args=['kezdo']))
        response = self.client.get(reverse('kampany', args=['kezdo']))
        self.assertContains(response, '<svg></svg>', html=True)
        self.assertEqual(self.client.get(reverse('kampany', args=['nincs'])).status_code, 404)

    def test_regi_slug_nelkuli_kampany_es_id_cim(self):
        self.kampany.slug = None
        self.kampany.save(update_fields=['slug'])
        self.assertContains(self.client.get(reverse('kampanyok')), 'slugot az adminisztrációban be kell állítani')
        self.assertContains(self.client.get(reverse('kampany', args=[str(self.kampany.pk)])), 'Kezdő kampány')

    def test_nem_admin_nem_latja_a_kampanyokat(self):
        self.client.force_login(User.objects.create_user(username='diak'))
        self.assertEqual(self.client.get(reverse('kampanyok')).status_code, 302)
        self.assertEqual(self.client.get(reverse('kampany', args=['kezdo'])).status_code, 302)


class KijelentkezesTests(TestCase):
    def test_git_profil_nelkuli_felhasznalo_kijelentkezhet(self):
        user = User.objects.create_user(username='felelos')
        user.groups.add(Group.objects.create(name='kozossegi_szolgalatos'))
        client = Client(enforce_csrf_checks=True)
        client.force_login(user)

        for url in ('/', reverse('kozossegi_szolgalat'), reverse('kozossegi_szolgalat_user', args=[user.pk])):
            response = client.get(url)
            self.assertContains(response, 'action="/accounts/logout/"')
            self.assertContains(response, 'name="csrfmiddlewaretoken"')

        response = client.post(reverse('logout'), {'csrfmiddlewaretoken': client.cookies['csrftoken'].value})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('_auth_user_id', client.session)

    def test_naplo_valaszto_tartalmazza_a_kijelentkezest(self):
        user = User.objects.create_user(username='diak')
        request = RequestFactory().get('/naplo/')
        request.user = user
        html = render_to_string('app_naplo/valaszto.html', {'cim': 'Napló', 'linkek': []}, request=request)
        self.assertIn('action="/accounts/logout/"', html)
        self.assertIn('Kijelentkezés', html)


class NyelvTests(TestCase):
    def test_feladat_nyelv_nelkul_es_nyelv_torlese_utan(self):
        nyelv = Nyelv.objects.create(nev='Python', slug='python', regexpattern=r'\.py$')
        feladat = Feladat.objects.create(nev='Feladat', slug='feladat', url='https://example.com')
        self.assertIsNone(feladat.nyelv)
        feladat.nyelv = nyelv
        feladat.save()
        nyelv.delete()
        feladat.refresh_from_db()
        self.assertIsNone(feladat.nyelv)

    def test_ikon_feltoltese(self):
        image = BytesIO()
        Image.new('RGB', (1, 1)).save(image, format='PNG')
        icon = SimpleUploadedFile('python.png', image.getvalue(), content_type='image/png')
        form_class = modelform_factory(Nyelv, fields=['nev', 'slug', 'regexpattern', 'ikon'])
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            form = form_class({'nev': 'Python', 'slug': 'python', 'regexpattern': r'\.py$'}, {'ikon': icon})
            self.assertTrue(form.is_valid(), form.errors)
            nyelv = form.save()
            self.assertTrue(nyelv.ikon.storage.exists(nyelv.ikon.name))

    def test_svg_ikon_feltoltese(self):
        tartalom = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path d="M0 0h8v8z"/></svg>'
        icon = SimpleUploadedFile(
            'python.svg', tartalom,
            content_type='image/svg+xml',
        )
        form_class = modelform_factory(Nyelv, fields=['nev', 'slug', 'regexpattern', 'ikon'])
        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            form = form_class({'nev': 'Python', 'slug': 'python', 'regexpattern': r'\.py$'}, {'ikon': icon})
            self.assertTrue(form.is_valid(), form.errors)
            nyelv = form.save()
            self.assertEqual(nyelv.ikon.read(), tartalom)

    def test_veszelyes_svg_elutasitasa(self):
        form_class = modelform_factory(Nyelv, fields=['nev', 'slug', 'regexpattern', 'ikon'])
        for tartalom in (
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>',
            b'<svg xmlns="http://www.w3.org/2000/svg"><use href="https://example.com/a.svg#x"/></svg>',
            b'<!DOCTYPE svg [<!ENTITY x "test">]><svg xmlns="http://www.w3.org/2000/svg">&x;</svg>',
        ):
            with self.subTest(tartalom=tartalom):
                icon = SimpleUploadedFile('icon.svg', tartalom, content_type='image/svg+xml')
                form = form_class({'nev': 'Python', 'slug': 'python', 'regexpattern': r'\.py$'}, {'ikon': icon})
                self.assertFalse(form.is_valid())
                self.assertIn('ikon', form.errors)


class FeladatSlugokTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin')
        self.admin.groups.add(Group.objects.create(name='adminisztrator'))
        self.regi = Feladat.objects.create(nev='Régi', slug='regi_feladat', url='https://example.com/regi')
        self.uj = Feladat.objects.create(nev='Új', slug='uj-feladat', url='https://example.com/uj')
        self.factory = RequestFactory()

    @patch('APP.views.render', return_value=HttpResponse())
    def test_csak_a_regi_slugos_feladatok_latszanak(self, render):
        request = self.factory.get('/')
        request.user = self.admin
        feladat_slugok(request)
        formok = render.call_args.args[2]['formok']
        self.assertEqual([form.instance.pk for form in formok], [self.regi.pk])

    @patch('APP.views.redirect', return_value=HttpResponse())
    @patch('APP.views.messages.success')
    def test_mentes_csak_a_regi_slugos_feladatot_modositja(self, success, redirect):
        request = self.factory.post('/', {
            f'{self.regi.pk}-slug': 'uj-slug',
            f'{self.uj.pk}-slug': 'illetéktelen',
        })
        request.user = self.admin
        feladat_slugok(request)
        self.regi.refresh_from_db()
        self.uj.refresh_from_db()
        self.assertEqual(self.regi.slug, 'uj-slug')
        self.assertEqual(self.uj.slug, 'uj-feladat')


class AIBiralatFelulettests(TestCase):
    def setUp(self):
        self.tanar = User.objects.create_user(username='tanar')
        self.tanar.groups.add(Group.objects.create(name='tanar'))
        self.mentor = User.objects.create_user(username='mentor')
        diak = User.objects.create_user(username='diak')
        Mentoral.objects.create(mentor=self.tanar, mentoree=diak)
        Mentoral.objects.create(mentor=self.mentor, mentoree=diak)
        hatarido = timezone.now() + timedelta(days=1)
        feladat = Feladat.objects.create(nev='Feladat', slug='feladat', url='https://example.com')
        kituzes = Kituzes.objects.create(
            tanar=self.tanar, group=Group.objects.create(name='osztaly'), feladat=feladat, hatarido=hatarido
        )
        self.hf = Hf.objects.create(kituzes=kituzes, user=diak, hatarido=hatarido, allapot='NINCS_BIRALAT')
        AIModel.objects.create(nev='Első modell', API_name='elso-modell.1')
        AIModel.objects.create(nev='Második modell', API_name='masodik-modell')

    @patch.object(Hf, 'megoldasai_es_biralatai', return_value=[])
    def megjelenites(self, user, _):
        request = RequestFactory().get('/')
        request.user = user
        return ujhf(request, self.hf.pk)

    def test_tanar_latja_a_modellvalasztot(self):
        response = self.megjelenites(self.tanar)
        self.assertContains(response, '<option value="elso-modell.1">Első modell</option>')
        self.assertContains(response, '<option value="masodik-modell">Második modell</option>')
        self.assertContains(response, 'id="ai-biralat"')

    def test_nem_tanar_mentor_nem_latja(self):
        response = self.megjelenites(self.mentor)
        self.assertNotContains(response, 'id="ai-modell"')
        self.assertNotContains(response, 'id="ai-biralat"')

    @override_settings(MEDIA_URL='/media/')
    def test_nyelvikon_megjelenik_mindket_reszletnezetben(self):
        nyelv = Nyelv.objects.create(nev='C++', slug='cpp', regexpattern=r'\.cpp$', ikon='nyelvek/cpp.svg')
        feladat = self.hf.kituzes.feladat
        feladat.nyelv = nyelv
        feladat.save(update_fields=['nyelv'])
        response = self.megjelenites(self.mentor)
        self.assertContains(response, 'class="hf-nyelv-ikon"', count=2)
        self.assertContains(response, 'src="/media/nyelvek/cpp.svg"', count=2)
        self.assertContains(response, 'alt="C++"', count=2)

    def test_nyelv_vagy_ikon_nelkul_nincs_kep(self):
        self.assertNotContains(self.megjelenites(self.mentor), 'class="hf-nyelv-ikon"')
        feladat = self.hf.kituzes.feladat
        feladat.nyelv = Nyelv.objects.create(nev='C++', slug='cpp', regexpattern=r'\.cpp$')
        feladat.save(update_fields=['nyelv'])
        self.assertNotContains(self.megjelenites(self.mentor), 'class="hf-nyelv-ikon"')


class SzervezetiKituzesTests(TestCase):
    def setUp(self):
        evfolyam = patch('APP.models.evfolyam_szamitas', return_value=11)
        evfolyam.start()
        self.addCleanup(evfolyam.stop)
        self.tanar = User.objects.create_user(username='tanar')
        self.tanar.groups.add(Group.objects.create(name='tanar'))
        self.csoport = Group.objects.create(name='22.F')
        HaziCsoport.objects.create(group=self.csoport, ev=22, szekcio='F', tagozat='info', egyeb='')
        self.diak = User.objects.create_user(username='diak', last_name='Nagy', first_name='Ágnes')
        self.diak.groups.add(self.csoport)
        Git.objects.create(user=self.diak, username='diak-gh', email='', platform='')
        self.mentor = User.objects.create_user(username='mentor')
        Git.objects.create(user=self.mentor, username='mentor-gh', email='', platform='')
        Mentoral.objects.create(mentor=self.mentor, mentoree=self.diak)
        self.feladat = Feladat.objects.create(nev='Feladat', slug='3000J', url='https://example.com')
        self.data = {'csoportid': self.csoport.pk, 'feladatid': self.feladat.pk, 'hatarido': '2026-12-20', 'diakid': self.diak.pk}

    def ker(self, user=None):
        request = APIRequestFactory().post('/', self.data, format='json')
        force_authenticate(request, user=user or self.tanar)
        return create_szervezeti_kituzes(request)

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Github')
    def test_elokeszites_nem_hoz_letre_se_kituzest_se_repot(self, github):
        self.data['elokeszites'] = True
        response = self.ker()
        self.assertEqual(response.data['diakok'], [{'id': self.diak.pk, 'nev': 'Ágnes Nagy'}])
        self.assertFalse(Kituzes.objects.exists())
        github.assert_not_called()

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Github')
    def test_csoporton_kivuli_tanulora_nem_indithato(self, github):
        self.data['diakid'] = self.mentor.pk
        self.assertEqual(self.ker().status_code, 400)
        github.assert_not_called()

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Github')
    def test_hianyzo_hazicsoport_es_evfolyam(self, github):
        hazicsoport = self.csoport.hazicsoport
        self.data['elokeszites'] = True
        with patch('APP.models.evfolyam_szamitas', return_value=None):
            self.assertIn('évfolyamra', self.ker().data['uzenet'])
        hazicsoport.delete()
        self.assertIn('nem tartozik házicsoport', self.ker().data['uzenet'])
        github.assert_not_called()

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    def test_meglevo_regi_nevu_repo_ujrahasznalata(self, github, frissites):
        szervezet = github.return_value.get_organization.return_value
        repo = szervezet.get_repo.return_value
        repo.private = True
        repo.html_url = 'https://github.com/iskola/11f-3000J-nagy-agnes'
        repo.add_to_collaborators.return_value = object()
        self.ker()
        hf = Hf.objects.get()
        hf.url = 'https://github.com/iskola/22_f-3000J-nagy-agnes'
        hf.save(update_fields=['url'])
        repo.html_url = hf.url
        szervezet.get_repo.reset_mock()

        with patch('APP.models.evfolyam_szamitas', return_value=12):
            self.ker()

        szervezet.get_repo.assert_called_once_with('22_f-3000J-nagy-agnes')
        szervezet.create_repo.assert_not_called()
        hf.refresh_from_db()
        self.assertEqual(hf.url, repo.html_url)

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    def test_mas_szervezet_repojat_nem_irja_felul(self, github, frissites):
        szervezet = github.return_value.get_organization.return_value
        repo = szervezet.get_repo.return_value
        repo.private = True
        repo.html_url = 'https://github.com/iskola/11f-3000J-nagy-agnes'
        repo.add_to_collaborators.return_value = object()
        self.ker()
        hf = Hf.objects.get()
        hf.url = 'https://github.com/masik/repo'
        hf.save(update_fields=['url'])
        szervezet.get_repo.reset_mock()

        response = self.ker()

        self.assertIn('másik vagy érvénytelen repó', response.data['uzenet'])
        szervezet.get_repo.assert_not_called()
        hf.refresh_from_db()
        self.assertEqual(hf.url, 'https://github.com/masik/repo')

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    @patch('APP.views_api.requests.get')
    def test_repok_jogosultsagok_es_ujraprobalas(self, get, github, frissites):
        repo = MagicMock(private=True, html_url='https://github.com/iskola/11f-3000J-nagy-agnes')
        repo.add_to_collaborators.side_effect = [None, object(), None, None]
        repo.get_collaborator_permission.side_effect = ['write', 'write', 'read']
        get.return_value.status_code = 200
        get.return_value.json.return_value = {'role_name': 'read'}
        github.return_value.get_organization.return_value.get_repo.return_value = repo

        elso = self.ker()
        masodik = self.ker()

        self.assertIn('meghívó elfogadására vár: mentor-gh', elso.data['uzenet'])
        self.assertEqual(masodik.status_code, 200)
        self.assertEqual(Hf.objects.count(), 1)
        self.assertEqual(Hf.objects.get().url, repo.html_url)
        repo.add_to_collaborators.assert_any_call('diak-gh', permission='push')
        repo.add_to_collaborators.assert_any_call('mentor-gh', permission='pull')
        get.assert_called_once_with(
            'https://api.github.com/repos/iskola/11f-3000J-nagy-agnes/collaborators/mentor-gh/permission',
            headers={'Authorization': 'Bearer test-token', 'Accept': 'application/vnd.github+json'},
            timeout=15,
            allow_redirects=False,
        )
        self.assertNotIn('magasabb tényleges jogosultság', masodik.data['uzenet'])

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    @patch('APP.views_api.requests.get')
    def test_triage_mentor_jog_jelzese(self, get, github, frissites):
        repo = MagicMock(private=True, html_url='https://github.com/iskola/11f-3000J-nagy-agnes')
        repo.add_to_collaborators.return_value = None
        repo.get_collaborator_permission.side_effect = ['write', 'read']
        github.return_value.get_organization.return_value.get_repo.return_value = repo
        get.return_value.status_code = 200
        get.return_value.json.return_value = {'role_name': 'triage'}

        response = self.ker()

        self.assertIn('magasabb tényleges jogosultság: mentor-gh', response.data['uzenet'])

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    @patch('APP.views_api.requests.get')
    def test_hianyzo_szerepkor_hibat_jelez(self, get, github, frissites):
        repo = MagicMock(private=True, html_url='https://github.com/iskola/11f-3000J-nagy-agnes')
        repo.add_to_collaborators.return_value = None
        repo.get_collaborator_permission.side_effect = ['write', 'read']
        github.return_value.get_organization.return_value.get_repo.return_value = repo
        get.return_value.status_code = 200
        get.return_value.json.return_value = {}

        with self.assertLogs('APP.views_api', level='ERROR'):
            response = self.ker()

        self.assertIn('jogosultság ellenőrzése sikertelen: mentor-gh', response.data['uzenet'])

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    def test_hianyzo_repo_letrehozasa_es_emelt_mentor_jog_jelzese(self, github, frissites):
        szervezet = github.return_value.get_organization.return_value
        szervezet.get_repo.side_effect = GithubException(404, {'message': 'Not Found'}, None)
        repo = szervezet.create_repo.return_value
        repo.private = True
        repo.html_url = 'https://github.com/iskola/11f-3000J-nagy-agnes'
        repo.add_to_collaborators.return_value = None
        repo.get_collaborator_permission.side_effect = ['write', 'admin']

        response = self.ker()

        szervezet.create_repo.assert_called_once_with('11f-3000J-nagy-agnes', private=True)
        self.assertIn('magasabb tényleges jogosultság: mentor-gh', response.data['uzenet'])
        self.assertEqual(Hf.objects.get().url, repo.html_url)

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Github')
    def test_nyilvanos_repoba_nem_ad_hozza_felhasznalokat(self, github):
        repo = MagicMock(private=False)
        github.return_value.get_organization.return_value.get_repo.return_value = repo
        response = self.ker()
        self.assertIn('nem privát', response.data['uzenet'])
        repo.add_to_collaborators.assert_not_called()
        self.assertFalse(Hf.objects.exists())

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    def test_sikertelen_jogosultsag_kijelzese(self, github, frissites):
        repo = MagicMock(private=True, html_url='https://github.com/iskola/11f-3000J-nagy-agnes')
        repo.add_to_collaborators.side_effect = [
            None,
            GithubException(403, {
                'message': 'Resource not accessible by personal access token',
                'errors': [{'resource': 'Invitation', 'code': 'forbidden', 'message': 'test-token'}],
            }, {'X-GitHub-Request-Id': 'ABC123'}),
        ]
        repo.get_collaborator_permission.return_value = 'write'
        github.return_value.get_organization.return_value.get_repo.return_value = repo

        with self.assertLogs('APP.views_api', level='ERROR'):
            response = self.ker()

        self.assertIn('hozzáférés kiosztása sikertelen: mentor-gh', response.data['uzenet'])
        self.assertIn('HTTP 403', response.data['uzenet'])
        self.assertIn('Resource not accessible by personal access token', response.data['uzenet'])
        self.assertIn('Invitation; forbidden; [TOKEN ELREJTVE]', response.data['uzenet'])
        self.assertIn('GitHub kérésazonosító: ABC123', response.data['uzenet'])
        self.assertNotIn('test-token', response.data['uzenet'])
        self.assertIn('hozzáférés ellenőrizve: diak-gh', response.data['uzenet'])
        self.assertEqual(Hf.objects.get().url, repo.html_url)

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    def test_jogosultsag_lekerdezes_hibaja_nem_meghivasi_hiba(self, github, frissites):
        repo = MagicMock(private=True, html_url='https://github.com/iskola/11f-3000J-nagy-agnes')
        repo.add_to_collaborators.return_value = None
        repo.get_collaborator_permission.side_effect = [
            'write', GithubException(403, {'message': 'No permission'}, None),
        ]
        github.return_value.get_organization.return_value.get_repo.return_value = repo

        with self.assertLogs('APP.views_api', level='ERROR'):
            response = self.ker()

        self.assertIn('jogosultság ellenőrzése sikertelen: mentor-gh: HTTP 403; No permission', response.data['uzenet'])
        self.assertNotIn('hozzáférés kiosztása sikertelen', response.data['uzenet'])

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Git.update_counts_mentoralt_miatt')
    @patch('APP.views_api.Github')
    def test_diak_alacsonyabb_jog_jelzese(self, github, frissites):
        repo = MagicMock(private=True, html_url='https://github.com/iskola/11f-3000J-nagy-agnes')
        repo.add_to_collaborators.side_effect = [None, object()]
        repo.get_collaborator_permission.return_value = 'read'
        github.return_value.get_organization.return_value.get_repo.return_value = repo

        response = self.ker()

        self.assertIn('a kértnél alacsonyabb tényleges jogosultság: diak-gh (kért: push, tényleges: read)',
                      response.data['uzenet'])

    @patch('APP.views_api.local_settings.GITHUB_TOKEN', 'test-token', create=True)
    @patch('APP.views_api.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
    @patch('APP.views_api.Github')
    def test_azonos_reponevekkel_nem_indul_el(self, github):
        masik = User.objects.create_user(username='masik', last_name='Nagy', first_name='Ágnes')
        masik.groups.add(self.csoport)
        Git.objects.create(user=masik, username='masik-gh', email='', platform='')
        response = self.ker()
        self.assertEqual(response.status_code, 400)
        self.assertIn('ugyanaz a repónév', response.data['uzenet'])
        github.assert_not_called()
        self.assertFalse(Kituzes.objects.exists())

    @patch('APP.views_api.Github')
    def test_diak_nem_indithatja(self, github):
        response = self.ker(self.diak)
        self.assertEqual(response.status_code, 403)
        github.assert_not_called()


@patch('APP.szervezeti_torles.local_settings.GITHUB_TOKEN', 'test-token', create=True)
@patch('APP.szervezeti_torles.local_settings.GITHUB_ORGANISATION', 'iskola', create=True)
class SzervezetiTorlesTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('admin', 'admin@example.com', 'test')
        self.client.force_login(self.admin)
        self.diak = User.objects.create_user('diak')
        Git.objects.create(user=self.diak, username='diak', email='', platform='')
        csoport = Group.objects.create(name='11f')
        feladat = Feladat.objects.create(nev='Feladat', slug='f', url='https://example.com')
        self.kituzes = Kituzes.objects.create(tanar=self.admin, group=csoport, feladat=feladat)
        self.hf = Hf.objects.create(kituzes=self.kituzes, user=self.diak, hatarido=timezone.now(),
                                    url='https://github.com/iskola/repo')
        self.mo = Mo.objects.create(hf=self.hf, szoveg='megoldás')
        self.biralat = Biralat.objects.create(mo=self.mo, mentor=self.admin, szoveg='ok', itelet='Elfogadva',
                                             kozossegi_szolgalati_percek=0)
        self.url = reverse('admin:APP_kituzes_changelist')
        self.data = {'action': 'szervezeti_torles', '_selected_action': [str(self.kituzes.pk)]}

    def megerosites(self):
        response = self.client.post(self.url, self.data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'iskola')
        return {**self.data, 'megerosit': '1', 'snapshot': response.context['snapshot']}

    @patch('APP.szervezeti_torles.Git.update_counts_mentoralt_miatt')
    @patch('APP.szervezeti_torles.Github')
    def test_megerosites_utan_repo_es_kaszkad_torles(self, github, frissites):
        data = self.megerosites()
        github.assert_not_called()
        repo = github.return_value.get_organization.return_value.get_repo.return_value
        repo.private = True
        repo.full_name = 'iskola/repo'
        self.client.post(self.url, data)
        repo.delete.assert_called_once_with()
        self.assertFalse(Kituzes.objects.filter(pk=self.kituzes.pk).exists())
        self.assertFalse(Hf.objects.filter(pk=self.hf.pk).exists())
        self.assertFalse(Mo.objects.filter(pk=self.mo.pk).exists())
        self.assertFalse(Biralat.objects.filter(pk=self.biralat.pk).exists())
        frissites.assert_called_once()

    @patch('APP.szervezeti_torles.Github')
    def test_github_hiba_eseten_minden_adat_megmarad(self, github):
        data = self.megerosites()
        repo = github.return_value.get_organization.return_value.get_repo.return_value
        repo.private = True
        repo.full_name = 'iskola/repo'
        repo.delete.side_effect = GithubException(403, {'message': 'Forbidden'}, None)
        response = self.client.post(self.url, data, follow=True)
        self.assertContains(response, 'GitHub-törlés sikertelen')
        self.assertTrue(Kituzes.objects.filter(pk=self.kituzes.pk).exists())
        self.assertTrue(Biralat.objects.filter(pk=self.biralat.pk).exists())

    @patch('APP.szervezeti_torles.Git.update_counts_mentoralt_miatt')
    @patch('APP.szervezeti_torles.Github')
    def test_404_ujraprobalkozaskor_toroltnek_szamit(self, github, frissites):
        data = self.megerosites()
        github.return_value.get_organization.return_value.get_repo.side_effect = GithubException(404, {}, None)
        self.client.post(self.url, data)
        self.assertFalse(Kituzes.objects.filter(pk=self.kituzes.pk).exists())

    @patch('APP.szervezeti_torles.Git.update_counts_mentoralt_miatt')
    @patch('APP.szervezeti_torles.Github')
    def test_reszleges_hiba_utan_ujraprobalhato(self, github, frissites):
        masik_diak = User.objects.create_user('masik')
        Git.objects.create(user=masik_diak, username='masik', email='', platform='')
        Hf.objects.create(kituzes=self.kituzes, user=masik_diak, hatarido=timezone.now(),
                          url='https://github.com/iskola/masik')
        data = self.megerosites()
        szervezet = github.return_value.get_organization.return_value
        elso = MagicMock(private=True, full_name='iskola/repo')
        masik = MagicMock(private=True, full_name='iskola/masik')
        szervezet.get_repo.side_effect = [elso, GithubException(403, {'message': 'Forbidden'}, None)]
        self.client.post(self.url, data)
        elso.delete.assert_called_once()
        self.assertEqual(Hf.objects.filter(kituzes=self.kituzes).count(), 2)
        self.assertTrue(Biralat.objects.filter(pk=self.biralat.pk).exists())

        data = self.megerosites()
        szervezet.get_repo.side_effect = [GithubException(404, {}, None), masik]
        self.client.post(self.url, data)
        masik.delete.assert_called_once()
        self.assertFalse(Kituzes.objects.filter(pk=self.kituzes.pk).exists())

    @patch('APP.szervezeti_torles.Git.update_counts_mentoralt_miatt')
    @patch('APP.szervezeti_torles.Github')
    def test_repo_nelkul_nem_hivja_a_githubot(self, github, frissites):
        self.hf.url = 'https://github.com/'
        self.hf.save(update_fields=['url'])
        self.client.post(self.url, self.megerosites())
        github.assert_not_called()
        self.assertFalse(Kituzes.objects.filter(pk=self.kituzes.pk).exists())

    @patch('APP.szervezeti_torles.Github')
    def test_atiranyitott_repora_nem_torol(self, github):
        data = self.megerosites()
        repo = github.return_value.get_organization.return_value.get_repo.return_value
        repo.private = True
        repo.full_name = 'iskola/masik'
        response = self.client.post(self.url, data, follow=True)
        self.assertContains(response, 'átirányított')
        repo.delete.assert_not_called()
        self.assertTrue(Kituzes.objects.filter(pk=self.kituzes.pk).exists())

    @patch('APP.szervezeti_torles.Github')
    def test_masik_hazi_altal_hasznalt_repo_nem_torolheto(self, github):
        masik = Kituzes.objects.create(tanar=self.admin, group=self.kituzes.group, feladat=self.kituzes.feladat)
        Hf.objects.create(kituzes=masik, user=self.diak, hatarido=timezone.now(),
                          url='https://github.com/ISKOLA/repo.git/')
        response = self.client.post(self.url, self.data, follow=True)
        self.assertContains(response, 'nem kijelölt')
        github.assert_not_called()
        self.assertTrue(Kituzes.objects.filter(pk=self.kituzes.pk).exists())

    @patch('APP.szervezeti_torles.Github')
    def test_url_megvaltozasakor_megerosites_ervenytelen(self, github):
        data = self.megerosites()
        self.hf.url = 'https://github.com/iskola/masik'
        self.hf.save(update_fields=['url'])
        response = self.client.post(self.url, data, follow=True)
        self.assertContains(response, 'adatai megváltoztak')
        github.assert_not_called()

    @patch('APP.szervezeti_torles.Github')
    def test_uj_megoldas_eseten_uj_megerosites_szukseges(self, github):
        data = self.megerosites()
        Mo.objects.create(hf=self.hf, szoveg='új megoldás')
        response = self.client.post(self.url, data, follow=True)
        self.assertContains(response, 'adatai megváltoztak')
        github.assert_not_called()

    @patch('APP.szervezeti_torles.Github')
    def test_mas_szervezet_repoja_nem_torolheto(self, github):
        self.hf.url = 'https://github.com/masik/repo'
        self.hf.save(update_fields=['url'])
        response = self.client.post(self.url, self.data, follow=True)
        self.assertContains(response, 'Nem a beállított szervezethez tartozó')
        github.assert_not_called()


class MarkdownFilterSecurityTests(SimpleTestCase):
    def test_removes_onerror_attribute(self):
        rendered = str(markdown('<img src="x" onerror="alert(1)">'))

        self.assertNotIn('onerror', rendered.lower())
        self.assertIn('<img', rendered.lower())

    def test_removes_script_elements(self):
        rendered = str(markdown('<script>alert(1)</script>'))

        self.assertNotIn('<script', rendered.lower())
        self.assertNotIn('alert(1)', rendered)

    def test_removes_javascript_link_protocol(self):
        rendered = str(markdown('[Kattints](javascript:alert(1))'))

        self.assertNotIn('javascript:', rendered.lower())

    def test_preserves_safe_markdown(self):
        rendered = str(markdown('**Kiemelt** és [link](https://example.com)'))

        self.assertIn('<strong>Kiemelt</strong>', rendered)
        self.assertIn('href="https://example.com"', rendered)


class KozossegiSzolgalatViewTests(SimpleTestCase):
    def setUp(self):
        self.request = RequestFactory().get('/')
        self.request.user = SimpleNamespace(id=1, is_authenticated=True)

    @patch('APP.views.render', return_value=HttpResponse())
    @patch('APP.views.KozossegiSzolgalatiOra.objects')
    @patch('APP.views.KozossegiSzolgalatiOra.biralatokbol_orak')
    @patch('APP.views.User.objects')
    @patch('APP.views._kozossegi_szolgalat_felugyelo', return_value=False)
    def test_atvaltas_megelozi_orak_lekerdezeset(self, felugyelo, users, atvaltas, orak, render):
        user = SimpleNamespace(id=1)
        users.filter.return_value.first.return_value = user
        orak.filter.side_effect = lambda **kwargs: (
            atvaltas.assert_called_once_with(user) or orak.filter.return_value
        )
        orak.filter.return_value.order_by.return_value.prefetch_related.return_value = [
            SimpleNamespace(ora=2)
        ]

        kozossegi_szolgalat_user(self.request, 1)

        self.assertEqual(render.call_args.args[2]['osszeg'], 2)

    @patch('APP.views.KozossegiSzolgalatiOra.biralatokbol_orak')
    @patch('APP.views._kozossegi_szolgalat_felugyelo', return_value=False)
    @patch('APP.views.SajatResponse', return_value=HttpResponse(status=403))
    def test_jogosulatlan_megtekintes_nem_valt_at(self, response, felugyelo, atvaltas):
        kozossegi_szolgalat_user(self.request, 2)
        atvaltas.assert_not_called()
