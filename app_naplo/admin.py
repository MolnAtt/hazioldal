from django.contrib import admin
from django import forms
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.core.exceptions import PermissionDenied
from APP.admin import TanuloValaszto
from APP.models import Git
from .models import Dolgozat, Lezaras, Tema, NaploCsoport
from django.contrib.auth.models import User, Group
from .forms import DolgozatForm


def teljes_osztaly_hozzarendelese(modeladmin, request, queryset):
    for a_dolgozat in queryset:
        a_dolgozat.tanulok = [t.id for t in sorted(User.objects.filter(groups__name=a_dolgozat.osztaly.name), key=lambda u: u.last_name+u.first_name )]
        a_dolgozat.save()
teljes_osztaly_hozzarendelese.short_description = "Teljes csoport hozzárendelése" 


def list2matrix(elemek, N, M):
    K = len(elemek)
    if K != N*M: 
        raise Exception(f'Baj van, az elemek száma nem egyezik a sorok és oszlopok számával! {K} =!= {N}*{M}')
    else:
        return [elemek[i:i+M] for i in range(0,K,M)]

def pontmatrix_helyreallitasa(modeladmin, request, queryset):
    for a_dolgozat in queryset:
        a_dolgozat.matrix = list2matrix([ singleton[0] for singleton in a_dolgozat.matrix], len(a_dolgozat.tanulok), len(a_dolgozat.feladatok))
        a_dolgozat.save()
pontmatrix_helyreallitasa.short_description = "Helyreállítás: pontmátrix" 

def matrix_inicializalasa(modeladmin, request, queryset):
    for a_dolgozat in queryset:
        a_dolgozat.matrix_inicializalasa()
matrix_inicializalasa.short_description = "Mátrix inicializálása" 



class DolgozatAdmin(admin.ModelAdmin):
    # list_display = ('first_name', 'last_name', 'email')
    # ordering = ['ev']
    form = DolgozatForm
    actions = [
            teljes_osztaly_hozzarendelese,
            pontmatrix_helyreallitasa,
            matrix_inicializalasa,
        ]
    list_per_page = 200
    
    

admin.site.register(Dolgozat, DolgozatAdmin)



class LezarasAdmin(admin.ModelAdmin):
    ordering = ['datum']
    # actions = []
    list_per_page = 200
    
admin.site.register(Lezaras, LezarasAdmin)

class TemaAdmin(admin.ModelAdmin):
    # actions = []
    list_per_page = 200
    
admin.site.register(Tema, TemaAdmin)


class NaploCsoportAdminForm(forms.ModelForm):
    tanulok = TanuloValaszto(
        queryset=Git.objects.select_related('user').order_by('user__last_name', 'user__first_name', 'user__username'),
        required=False,
        label='Tanulók',
        help_text='Másik naplócsoporthoz rendelt profil kiválasztása áthelyezi azt ebbe a csoportba.',
        widget=FilteredSelectMultiple('tanulók', False),
    )

    class Meta:
        model = NaploCsoport
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.initial['tanulok'] = self.instance.tanulok.all()


@admin.register(NaploCsoport)
class NaploCsoportAdmin(admin.ModelAdmin):
    form = NaploCsoportAdminForm
    list_display = ['__str__', 'group', 'ev', 'evfolyam', 'szekcio', 'tagozat', 'egyeb']
    ordering = ['ev', 'szekcio']
    list_per_page = 200

    def save_related(self, request, form, formsets, change):
        if 'tanulok' in form.changed_data and not request.user.has_perm('APP.change_git'):
            raise PermissionDenied
        super().save_related(request, form, formsets, change)
        if 'tanulok' in form.changed_data:
            tanulok = form.cleaned_data['tanulok']
            form.instance.tanulok.exclude(pk__in=tanulok).update(naplocsoport=None)
            tanulok.update(naplocsoport=form.instance)
