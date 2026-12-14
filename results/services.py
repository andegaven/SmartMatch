from django.core.exceptions import ValidationError
from django.db import transaction

from .models import AnalysisResult, AnalysisType, RequirementResult


@transaction.atomic
def save_result(*, requirements=(), **result_fields):
    """Validate and persist a completed analysis and its requirement assessments."""
    result = AnalysisResult(**result_fields)
    result.full_clean()
    requirements = tuple(requirements)
    if bool(requirements) != (result.analysis_type == AnalysisType.MATCHING):
        raise ValidationError("Оценки требований обязательны только для сопоставления.")
    result.save()
    rows = [RequirementResult(analysis=result, **fields) for fields in requirements]
    for row in rows:
        row.full_clean()
    RequirementResult.objects.bulk_create(rows)
    return result
