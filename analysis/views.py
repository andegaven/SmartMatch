from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from results.models import AnalysisType, Mode

from .forms import ModeForm, TextForm
from .gigachat import GigaChatError
from .services import NoRequirementsError, run_analysis


@login_required
@require_POST
def switch_mode(request):
    form = ModeForm(request.POST)
    if form.is_valid():
        request.session["mode"] = form.cleaned_data["mode"]
    selected_type = request.POST.get("type")
    query = {"type": selected_type} if selected_type in AnalysisType.values else None
    return redirect(reverse("workspace", query=query))


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def workspace(request):
    mode = request.session.get("mode")
    mode = Mode(mode) if mode in Mode.values else Mode.APPLICANT
    selected_type = request.GET.get("type")
    analysis_type = AnalysisType(selected_type) if selected_type in AnalysisType.values else AnalysisType.QUALITY
    form = TextForm(
        request.POST if request.method == "POST" else None,
        mode=mode,
        analysis_type=analysis_type,
    )
    if request.method == "POST" and form.is_valid():
        try:
            result = run_analysis(
                user=request.user, mode=mode, analysis_type=analysis_type, documents=form.cleaned_data,
            )
        except (GigaChatError, NoRequirementsError) as error:
            form.add_error(None, str(error))
        except ValidationError:
            form.add_error(None, "Не удалось сохранить результат анализа. Попробуйте ещё раз.")
        else:
            return redirect("result_detail", pk=result.pk)
    return render(request, "analysis/workspace.html", {
        "form": form,
        "mode": mode,
        "modes": tuple(Mode),
        "analysis_type": analysis_type,
        "analysis_types": tuple(AnalysisType),
    })
