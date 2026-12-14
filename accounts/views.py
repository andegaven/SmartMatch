from django.contrib.auth import login
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from .forms import RegistrationForm


@require_http_methods(["GET", "HEAD", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("workspace")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                user = form.save()
        except IntegrityError as error:
            constraint_errors = {
                "accounts_user_email_unique": ("email", "Этот адрес электронной почты уже используется."),
                "auth_user.username": ("username", "Этот логин уже используется."),
            }
            for constraint, (field, message) in constraint_errors.items():
                if constraint in str(error):
                    form.add_error(field, message)
                    break
            else:
                raise
        else:
            login(request, user)
            return redirect("workspace")
    return render(request, "registration/register.html", {"form": form})
