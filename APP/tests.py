from types import SimpleNamespace
from unittest.mock import patch

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from APP.templatetags.repofilterek import markdown
from APP.views import kozossegi_szolgalat_user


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
