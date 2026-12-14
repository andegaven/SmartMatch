from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from .models import AnalysisResult, AnalysisType, Category, Mode, RequirementResult, Status
from .services import save_result


def sample_result(user, **overrides):
    return {
        "user": user,
        "mode": Mode.APPLICANT,
        "analysis_type": AnalysisType.QUALITY,
        "resume_text": "Резюме участника учебного проекта",
        "summary": "Опыт описан",
        "recommendations": "Добавить сведения о роли в проекте",
        **overrides,
    }


class ResultTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owl")
        self.other = User.objects.create_user(username="fox")
        self.own = save_result(**sample_result(self.owner))
        self.foreign = save_result(**sample_result(self.other, summary="Чужой результат"))
        self.matching = save_result(
            **sample_result(
                self.owner, mode=Mode.EMPLOYER, analysis_type=AnalysisType.MATCHING,
                vacancy_text="Стажировка", match_percentage=0, recommendations="", summary="Учебное сопоставление",
            ),
            requirements=[{
                "requirement": "Тестирование", "category": Category.MANDATORY,
                "status": Status.NOT_SPECIFIED, "explanation": "Сведений об опыте нет.",
            }],
        )
        self.client.force_login(self.owner)

    def test_filter_and_ownership(self):
        url = reverse("history")
        self.assertQuerySetEqual(self.client.get(url).context["results"], [self.matching, self.own])
        response = self.client.get(url, {"mode": Mode.EMPLOYER, "analysis_type": AnalysisType.MATCHING})
        self.assertQuerySetEqual(response.context["results"], [self.matching])
        response = self.client.get(url, {"mode": Mode.EMPLOYER, "analysis_type": AnalysisType.QUALITY})
        self.assertQuerySetEqual(response.context["results"], [])
        self.assertTrue(self.client.get(url, {"mode": "invalid"}).context["form"].errors)

    def test_detail_and_delete(self):
        detail = reverse("result_detail", args=[self.matching.pk])
        delete = reverse("result_delete", args=[self.matching.pk])
        response = self.client.get(detail)
        self.assertContains(response, "Не указано")
        self.assertContains(response, "0,00%")
        self.assertEqual(self.client.get(reverse("result_detail", args=[self.foreign.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("result_delete", args=[self.foreign.pk])).status_code, 404)
        self.assertEqual(self.client.get(delete).status_code, 405)

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(csrf_client.post(delete).status_code, 403)
        csrf_client.get(detail)
        token = csrf_client.cookies["csrftoken"].value
        self.assertRedirects(csrf_client.post(delete, {"csrfmiddlewaretoken": token}), reverse("history"))
        self.assertFalse(AnalysisResult.objects.filter(pk=self.matching.pk).exists())
        self.assertFalse(RequirementResult.objects.exists())
        self.assertTrue(AnalysisResult.objects.filter(pk=self.foreign.pk).exists())

    def test_history_requires_login(self):
        self.client.logout()
        for name, args in [("history", []), ("result_detail", [self.own.pk])]:
            url = reverse(name, args=args)
            self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")
        self.assertEqual(self.client.post(reverse("result_delete", args=[self.own.pk])).status_code, 302)
        self.assertTrue(AnalysisResult.objects.filter(pk=self.own.pk).exists())

    def test_legacy_summary_and_recommendations_render_as_text(self):
        response = self.client.get(reverse("result_detail", args=[self.own.pk]))
        self.assertContains(response, "Опыт описан")
        self.assertContains(response, "Добавить сведения о роли в проекте")

    def test_invalid_assessment_rolls_back_entire_result(self):
        with self.assertRaises(ValidationError):
            save_result(
                **sample_result(self.owner, analysis_type=AnalysisType.MATCHING,
                                vacancy_text="Стажировка", match_percentage=25),
                requirements=[{
                    "requirement": "Тестирование", "category": Category.MANDATORY,
                    "status": "invalid", "explanation": "Сведений об опыте нет.",
                }],
            )
        self.assertEqual(self.owner.analyses.count(), 2)
        self.assertEqual(RequirementResult.objects.count(), 1)

    def test_sqlite_constraints(self):
        invalid_fields = [
            (self.own, {"mode": "invalid"}),
            (self.own, {"analysis_type": "invalid"}),
            (self.own, {"vacancy_text": "Лишний текст"}),
            (self.matching, {"match_percentage": 101}),
            (self.matching, {"match_percentage": None}),
            (self.matching.requirements.get(), {"category": "invalid"}),
            (self.matching.requirements.get(), {"status": "invalid"}),
        ]
        for instance, fields in invalid_fields:
            with self.subTest(fields=fields), self.assertRaises(IntegrityError), transaction.atomic():
                type(instance).objects.filter(pk=instance.pk).update(**fields)

    def test_user_deletion_cascades_to_results_and_requirements(self):
        self.owner.delete()
        self.assertFalse(RequirementResult.objects.exists())
        self.assertQuerySetEqual(AnalysisResult.objects.all(), [self.foreign])
