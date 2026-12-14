import json

from django.conf import settings
from django.db import models
from django.db.models import Q


class Mode(models.TextChoices):
    APPLICANT = "applicant", "Соискатель"
    EMPLOYER = "employer", "Работодатель"


class AnalysisType(models.TextChoices):
    QUALITY = "quality", "Анализ содержания"
    MATCHING = "matching", "Сопоставление"


class Category(models.TextChoices):
    MANDATORY = "mandatory", "Обязательное"
    DESIRABLE = "desirable", "Желательное"


class Status(models.TextChoices):
    MATCHED = "matched", "Соответствует"
    PARTIAL = "partial", "Частично соответствует"
    NOT_MATCHED = "not_matched", "Не соответствует"
    NOT_SPECIFIED = "not_specified", "Не указано"


class AnalysisResult(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="analyses")
    mode = models.CharField(max_length=9, choices=Mode.choices)
    analysis_type = models.CharField(max_length=8, choices=AnalysisType.choices)
    resume_text = models.TextField(blank=True)
    vacancy_text = models.TextField(blank=True)
    summary = models.TextField()
    recommendations = models.TextField(blank=True)
    match_percentage = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def quality_report(self):
        """Decode new quality reports while keeping older text results readable."""
        try:
            report = json.loads(self.summary)
            recommendations = json.loads(self.recommendations)
            if (
                isinstance(report, dict) and isinstance(report.get("summary"), str)
                and isinstance(report.get("issues"), list) and isinstance(recommendations, list)
            ):
                return {**report, "recommendations": recommendations, "structured": True}
        except (ValueError, RecursionError):
            pass
        return {
            "summary": self.summary,
            "issues": [],
            "recommendations": [self.recommendations] if self.recommendations else [],
            "structured": False,
        }

    @property
    def display_summary(self):
        if self.analysis_type == AnalysisType.QUALITY:
            return self.quality_report["summary"]
        return self.summary

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(condition=Q(mode__in=Mode.values), name="analysis_valid_mode"),
            models.CheckConstraint(condition=Q(analysis_type__in=AnalysisType.values), name="analysis_valid_type"),
            models.CheckConstraint(
                condition=Q(match_percentage__isnull=True) | Q(match_percentage__range=(0, 100)),
                name="analysis_percentage_range",
            ),
            models.CheckConstraint(condition=~Q(summary=""), name="analysis_summary_required"),
            models.CheckConstraint(
                condition=(
                    Q(analysis_type=AnalysisType.QUALITY, match_percentage__isnull=True)
                    & ~Q(recommendations="")
                    & (
                        (Q(mode=Mode.APPLICANT, vacancy_text="") & ~Q(resume_text=""))
                        | (Q(mode=Mode.EMPLOYER, resume_text="") & ~Q(vacancy_text=""))
                    )
                ) | (
                    Q(analysis_type=AnalysisType.MATCHING, match_percentage__isnull=False)
                    & ~Q(resume_text="") & ~Q(vacancy_text="")
                ),
                name="analysis_fields_by_type",
            ),
        ]


class RequirementResult(models.Model):
    analysis = models.ForeignKey(AnalysisResult, on_delete=models.CASCADE, related_name="requirements")
    requirement = models.TextField()
    category = models.CharField(max_length=9, choices=Category.choices)
    status = models.CharField(max_length=13, choices=Status.choices)
    explanation = models.TextField()

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.CheckConstraint(condition=Q(category__in=Category.values), name="requirement_valid_category"),
            models.CheckConstraint(condition=Q(status__in=Status.values), name="requirement_valid_status"),
        ]
