from decimal import Decimal, ROUND_HALF_UP

from results.models import Category, Status

WEIGHTS = {Category.MANDATORY: 2, Category.DESIRABLE: 1}
COEFFICIENTS = {
    Status.MATCHED: Decimal("1"),
    Status.PARTIAL: Decimal("0.5"),
    Status.NOT_MATCHED: Decimal("0"),
    Status.NOT_SPECIFIED: Decimal("0"),
}


def calculate_match_percentage(requirements):
    total_weight = 0
    points = Decimal("0")
    for requirement in requirements:
        try:
            weight = WEIGHTS[requirement["category"]]
            coefficient = COEFFICIENTS[requirement["status"]]
        except (KeyError, TypeError):
            raise ValueError("Недопустимая категория или статус требования.") from None
        total_weight += weight
        points += weight * coefficient
    if not total_weight:
        raise ValueError("Для сопоставления нужны требования.")
    return (points * 100 / total_weight).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
