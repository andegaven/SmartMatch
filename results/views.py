from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from .models import AnalysisType, Mode


class HistoryFilterForm(forms.Form):
    mode = forms.ChoiceField(
        label="Режим", choices=[("", "Все режимы"), *Mode.choices],
        required=False, widget=forms.Select(attrs={"class": "form-select"}),
    )
    analysis_type = forms.ChoiceField(
        label="Вид анализа", choices=[("", "Все виды анализа"), *AnalysisType.choices],
        required=False, widget=forms.Select(attrs={"class": "form-select"}),
    )


@login_required
@require_safe
def history(request):
    form = HistoryFilterForm(request.GET)
    results = request.user.analyses.all()
    if form.is_valid():
        results = results.filter(**{key: value for key, value in form.cleaned_data.items() if value})
    else:
        results = results.none()
    return render(request, "results/history.html", {"form": form, "results": results})


@login_required
@require_safe
def detail(request, pk):
    result = get_object_or_404(request.user.analyses.prefetch_related("requirements"), pk=pk)
    return render(request, "results/detail.html", {"result": result})


@login_required
@require_POST
def delete(request, pk):
    result = get_object_or_404(request.user.analyses.all(), pk=pk)
    result.delete()
    messages.success(request, "Результат удалён.")
    return redirect("history")
