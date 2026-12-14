from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.db.models.functions import Lower


class LoginForm(AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(label="Электронная почта", max_length=254)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_email(self):
        local, domain = self.cleaned_data["email"].rsplit("@", 1)
        try:
            email = f"{local.lower()}@{domain.lower().encode('idna').decode('ascii')}"
        except UnicodeError:
            raise forms.ValidationError("Введите корректный адрес электронной почты.") from None
        if len(email) > 254:
            raise forms.ValidationError("Адрес электронной почты слишком длинный.")
        if User.objects.alias(normalized_email=Lower("email")).filter(normalized_email=email).exists():
            raise forms.ValidationError("Этот адрес электронной почты уже используется.")
        return email

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"
