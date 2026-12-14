from django import forms

from results.models import AnalysisType, Mode


class ModeForm(forms.Form):
    mode = forms.ChoiceField(choices=Mode.choices)


class TextForm(forms.Form):
    resume_text = forms.CharField(
        label="Текст резюме",
        max_length=12000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 8}),
    )
    vacancy_text = forms.CharField(
        label="Текст вакансии",
        max_length=12000,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 8}),
    )

    def __init__(self, *args, mode, analysis_type, **kwargs):
        super().__init__(*args, **kwargs)
        if analysis_type == AnalysisType.QUALITY:
            del self.fields["vacancy_text" if mode == Mode.APPLICANT else "resume_text"]
