from django import forms

from .models import Feladat


class FeladatSlugForm(forms.ModelForm):
    class Meta:
        model = Feladat
        fields = ['slug']
