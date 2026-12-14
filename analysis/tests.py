import json
import ssl
import time
from decimal import Decimal
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from results.models import AnalysisResult, RequirementResult

from .gigachat import COMPLETIONS_URL, OAUTH_URL, GigaChatClient, GigaChatError
from .scoring import calculate_match_percentage
from .services import ASSESSMENT_PROMPT, EXTRACTION_PROMPT, NoRequirementsError, match_documents
from .services import VACANCY_QUALITY_PROMPT, RESUME_QUALITY_PROMPT, parse_assessments, parse_extraction, parse_quality

RESUME = "Учебный проект: каталог книг на Python."
VACANCY = "Требуется Python. Желателен опыт с SQL."
QUALITY = {"summary": "Учебный опыт описан.", "issues": [],
           "recommendations": ["Уточнить роль в проекте, если это применимо."]}
ROWS = [
    {"requirement": "Python", "category": "mandatory", "status": "matched", "explanation": "Указан Python."},
    {"requirement": "SQL", "category": "desirable", "status": "not_specified", "explanation": "SQL не указан."},
]
EXTRACTION = {
    "mandatory": [{"requirement": "Python", "source": "Требуется Python", "minimum_months": None}],
    "desirable": [{"requirement": "SQL", "source": "Желателен опыт с SQL", "minimum_months": None}],
}
ASSESSMENTS = {
    "summary": "Подтверждён Python.",
    "assessments": [
        {"id": 1, "status": "matched", "explanation": "Указан Python.", "evidence": "на Python",
         "duration_months": 6},
        {"id": 2, "status": "not_specified", "category": "mandatory", "explanation": "SQL не указан.",
         "evidence": None, "duration_months": None},
    ],
    "match_percentage": 99,
}


class WorkspaceTests(TestCase):
    def setUp(self):
        self.workspace = reverse("workspace")
        self.user = User.objects.create_user(username="owl")

    def test_login_required(self):
        self.assertRedirects(self.client.get(self.workspace), f"{reverse('login')}?next=/")

    def test_mode_switch_uses_same_account_and_persists(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.workspace), "Текст резюме")
        self.assertNotContains(self.client.get(self.workspace), "Текст вакансии")
        self.assertEqual(self.client.get(reverse("switch_mode")).status_code, 405)
        self.client.post(reverse("switch_mode"), {"mode": "employer"})
        self.client.post(reverse("switch_mode"), {"mode": "invalid"})
        response = self.client.get(self.workspace)
        self.assertContains(response, "Текст вакансии")
        self.assertNotContains(response, "Текст резюме")
        self.assertEqual(response.wsgi_request.user, self.user)

    def test_matching_preserves_text_on_validation_error(self):
        self.client.force_login(self.user)
        response = self.client.post(f"{self.workspace}?type=matching", {"resume_text": "Стажёр на учебном проекте"})
        self.assertFormError(response.context["form"], "vacancy_text", "Обязательное поле.")
        self.assertContains(response, "Стажёр на учебном проекте")
        self.assertFalse(AnalysisResult.objects.exists())

    @patch("analysis.services.client.complete")
    def test_quality_in_both_modes(self, complete):
        self.client.force_login(self.user)
        complete.return_value = json.dumps(QUALITY)
        for mode, document, prompt in [
            ("applicant", {"resume_text": RESUME}, RESUME_QUALITY_PROMPT),
            ("employer", {"vacancy_text": VACANCY}, VACANCY_QUALITY_PROMPT),
        ]:
            with self.subTest(mode=mode):
                self.client.post(reverse("switch_mode"), {"mode": mode})
                response = self.client.post(self.workspace, document)
                result = AnalysisResult.objects.get(mode=mode)
                self.assertEqual(result.resume_text, document.get("resume_text", ""))
                self.assertEqual(result.vacancy_text, document.get("vacancy_text", ""))
                self.assertIsNone(result.match_percentage)
                self.assertFalse(result.requirements.exists())
                self.assertEqual(complete.call_args.args, (prompt, document))
                self.assertRedirects(response, reverse("result_detail", args=[result.pk]))
                detail = self.client.get(response.url)
                for label in ["Общая оценка", "Выявленные недостатки", "Рекомендации", QUALITY["summary"]]:
                    self.assertContains(detail, label)

    @patch("analysis.services.client.complete")
    def test_matching_in_both_modes(self, complete):
        self.client.force_login(self.user)
        for mode in ("applicant", "employer"):
            with self.subTest(mode=mode):
                complete.reset_mock()
                complete.side_effect = [json.dumps(EXTRACTION), json.dumps(ASSESSMENTS)]
                self.assertRedirects(self.client.post(reverse("switch_mode"), {"mode": mode, "type": "matching"}),
                                     self.workspace + "?type=matching")
                form = self.client.get(self.workspace + "?type=matching").context["form"]
                self.assertEqual(set(form.fields), {"resume_text", "vacancy_text"})
                response = self.client.post(self.workspace + "?type=matching",
                                            {"resume_text": RESUME, "vacancy_text": VACANCY})
                result = AnalysisResult.objects.get(mode=mode, analysis_type="matching")
                request_one, request_two = [call.args[1] for call in complete.call_args_list]
                self.assertEqual(request_one, {"vacancy_text": VACANCY})
                self.assertEqual(set(request_two), {"resume_text", "requirements"})
                self.assertEqual([row["id"] for row in request_two["requirements"]], [1, 2])
                self.assertEqual(result.match_percentage, Decimal("66.67"))
                self.assertEqual((result.resume_text, result.vacancy_text), (RESUME, VACANCY))
                self.assertEqual(list(result.requirements.values(*ROWS[0].keys())), ROWS)
                self.assertRedirects(response, reverse("result_detail", args=[result.pk]))
                self.assertContains(self.client.get(response.url), "66,67%")

    @patch("analysis.services.client.complete")
    def test_model_and_api_errors_preserve_text_without_writing_history(self, complete):
        self.client.force_login(self.user)
        for code in ("authorization", "network", "timeout", "quota", "limit", "tls", "response"):
            complete.side_effect = GigaChatError(code)
            response = self.client.post(self.workspace, {"resume_text": RESUME})
            self.assertContains(response, str(complete.side_effect))
            self.assertContains(response, RESUME)
        complete.side_effect = None
        complete.return_value = '{"summary": "Результат", "issues": [null], "recommendations": []}'
        response = self.client.post(self.workspace, {"resume_text": RESUME})
        self.assertContains(response, "некорректный ответ")
        self.assertContains(response, RESUME)
        complete.reset_mock()
        complete.return_value = json.dumps({"mandatory": [], "desirable": []})
        response = self.client.post(self.workspace + "?type=matching",
                                    {"resume_text": RESUME, "vacancy_text": VACANCY})
        self.assertContains(response, "не найдены требования")
        self.assertContains(response, VACANCY)
        complete.assert_called_once()
        invalid = json.dumps({"summary": "Оценка", "assessments": []})
        complete.side_effect = [json.dumps(EXTRACTION), invalid, invalid]
        with self.assertLogs("analysis.services") as logs:
            response = self.client.post(self.workspace + "?type=matching",
                                        {"resume_text": RESUME, "vacancy_text": VACANCY})
        self.assertIn("attempt=2 reason=missing_ids retry=False", logs.output[-1])
        self.assertContains(response, "некорректный ответ")
        self.assertFalse(AnalysisResult.objects.exists())
        self.assertFalse(RequirementResult.objects.exists())


@patch("analysis.services.client.complete")
class MatchingRetryTests(SimpleTestCase):
    documents = {"resume_text": RESUME, "vacancy_text": VACANCY}
    extraction = json.dumps(EXTRACTION)
    assessment = json.dumps(ASSESSMENTS, ensure_ascii=False)

    def test_invalid_json_retries_extraction_only(self, complete):
        complete.side_effect = ["{", self.extraction, self.assessment]
        with self.assertLogs("analysis.services") as logs:
            _, rows = match_documents(self.documents)
        self.assertEqual(rows, ROWS)
        first, retry, assessment = complete.call_args_list
        self.assertEqual(first.args, (EXTRACTION_PROMPT, {"vacancy_text": VACANCY}))
        self.assertEqual(first.args[1], retry.args[1])
        self.assertTrue(retry.args[0].startswith(EXTRACTION_PROMPT))
        self.assertEqual(assessment.args[0], ASSESSMENT_PROMPT)
        self.assertIn("reason=invalid_json", logs.output[0])

    def test_bad_quote_retries_assessment_without_logging_content(self, complete):
        invalid = self.assessment.replace("на Python", "SECRET...")
        complete.side_effect = [self.extraction, invalid, self.assessment]
        with self.assertLogs("analysis.services") as logs:
            _, rows = match_documents(self.documents)
        self.assertEqual(rows, ROWS)
        _, first, retry = complete.call_args_list
        self.assertEqual(first.args[0], ASSESSMENT_PROMPT)
        self.assertTrue(retry.args[0].startswith(ASSESSMENT_PROMPT))
        self.assertEqual(first.args[1], retry.args[1])
        self.assertNotIn("SECRET", retry.args[0])
        self.assertEqual([r.getMessage() for r in logs.records], [
            "stage=assessment attempt=1 reason=quote_not_found retry=True"
        ])
        self.assertIsNone(logs.records[0].exc_info)

    def test_each_stage_has_one_retry(self, complete):
        complete.side_effect = ["[]", self.extraction, "{}", self.assessment]
        with self.assertLogs("analysis.services"):
            self.assertEqual(match_documents(self.documents)[1], ROWS)
        self.assertEqual(complete.call_count, 4)

    def test_duplicate_keys_exhaust_extraction_budget(self, complete):
        complete.return_value = '{"mandatory":[],"mandatory":[],"desirable":[]}'
        with self.assertLogs("analysis.services") as logs, self.assertRaises(GigaChatError):
            match_documents(self.documents)
        self.assertEqual(complete.call_count, 2)
        self.assertIn("attempt=2 reason=invalid_json retry=False", logs.output[-1])

    def test_no_requirements_is_not_a_validation_failure(self, complete):
        complete.return_value = '{"mandatory":[],"desirable":[]}'
        with self.assertRaises(NoRequirementsError):
            match_documents(self.documents)
        complete.assert_called_once()

    def test_no_retry_for_transport_or_http_errors(self, complete):
        for code, status in [("limit", 429), ("response", 400), ("network", None),
                             ("timeout", None), ("tls", None), ("authorization", 401)]:
            with self.subTest(code=code), self.assertLogs("analysis.services"):
                complete.reset_mock()
                complete.side_effect = GigaChatError(code, status)
                with self.assertRaises(GigaChatError):
                    match_documents(self.documents)
                complete.assert_called_once()

    def test_limit_on_assessment_retry_stops_immediately(self, complete):
        complete.side_effect = [self.extraction, "{}", GigaChatError("limit", 429)]
        with self.assertLogs("analysis.services") as logs, self.assertRaises(GigaChatError) as caught:
            match_documents(self.documents)
        self.assertEqual(caught.exception.status, 429)
        self.assertEqual(complete.call_count, 3)
        self.assertIn("stage=assessment attempt=2 reason=limit http=429 retry=False", logs.output[-1])


class ResponseTests(SimpleTestCase):
    def test_quality_accepts_empty_lists_and_fenced_json(self):
        raw = "```json\n" + json.dumps({**QUALITY, "recommendations": []}) + "\n```"
        self.assertEqual(parse_quality(raw), (QUALITY["summary"], [], []))

    def test_quality_rejects_invalid_json_and_fields(self):
        for raw in ("not json", "[]", '{"summary":"x","summary":"y"}',
                    *[json.dumps(fields) for fields in (
                        {"summary": "x", "recommendations": []},
                        {**QUALITY, "summary": " "},
                        {**QUALITY, "issues": "x"},
                        {**QUALITY, "recommendations": [""]},
                    )]):
            with self.subTest(raw=raw), self.assertRaises(GigaChatError):
                parse_quality(raw)

    def test_extraction_requires_vacancy_quotes_and_deduplicates(self):
        first = EXTRACTION["mandatory"][0]
        raw = json.dumps({**EXTRACTION, "mandatory": [first, {**first, "requirement": " python. "}]})
        self.assertEqual(len(parse_extraction(raw, VACANCY)), 2)
        for row in (None, {}, {**first, "source": "выдуманная цитата"}, {**first, "minimum_months": True}):
            with self.subTest(row=row), self.assertRaises(GigaChatError):
                parse_extraction(json.dumps({**EXTRACTION, "mandatory": [row]}), VACANCY)

    def test_assessment_requires_complete_ids_and_valid_evidence(self):
        requirements = parse_extraction(json.dumps(EXTRACTION), VACANCY)
        first, second = ASSESSMENTS["assessments"]
        for rows in ([first], [first, first], [first, {**second, "id": 3}],
                     [{**first, "evidence": "выдуманная цитата"}, second],
                     [{**first, "status": "unknown"}, second],
                     [{**first, "explanation": ""}, second]):
            with self.subTest(rows=rows), self.assertRaises(GigaChatError):
                parse_assessments(json.dumps({**ASSESSMENTS, "assessments": rows}), requirements, RESUME)

    def test_numeric_minimum_uses_evidenced_duration_instead_of_reported_status(self):
        vacancy = "Для допуска стаж работы от 18 месяцев."
        extraction = {"mandatory": [{"requirement": "Стаж работы от 18 месяцев",
                                     "source": "стаж работы от 18 месяцев", "minimum_months": 18}],
                      "desirable": []}
        requirements = parse_extraction(json.dumps(extraction), vacancy)
        for duration, resume, model_status, expected in (
            (6, "Стаж работы — 6 месяцев.", "not_specified", "not_matched"),
            (None, "Имею стаж работы.", "matched", "not_specified"),
            (18, "Стаж работы — 18 месяцев.", "not_matched", "matched"),
            (0, "Стажа работы нет.", "not_specified", "not_matched"),
        ):
            with self.subTest(duration=duration):
                assessment = {"id": 1, "duration_months": duration, "evidence": resume if duration is not None else None,
                              "status": model_status, "explanation": "Оценка модели."}
                _, rows = parse_assessments(json.dumps({"summary": "Оценка", "assessments": [assessment]}),
                                            requirements, resume)
                self.assertEqual(rows[0]["status"], expected)


class ScoreTests(SimpleTestCase):
    def test_full_partial_and_zero_scores(self):
        for status, expected in [
            ("matched", "100.00"), ("partial", "50.00"), ("not_matched", "0.00"), ("not_specified", "0.00"),
        ]:
            with self.subTest(status=status):
                self.assertEqual(calculate_match_percentage([{"category": "mandatory", "status": status}]),
                                 Decimal(expected))

    def test_mixed_weights_and_rounding(self):
        rows = [*ROWS, {"category": "desirable", "status": "partial"},
                {"category": "mandatory", "status": "not_matched"}]
        self.assertEqual(calculate_match_percentage(rows), Decimal("41.67"))

    def test_empty_and_invalid_values_raise(self):
        for rows in ([], [{"category": "x", "status": "matched"}], [{"category": "desirable", "status": "x"}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                calculate_match_percentage(rows)


@override_settings(GIGACHAT_CREDENTIALS="fake-test-credentials", GIGACHAT_MODEL="GigaChat-2-Pro")
class GigaChatClientTests(SimpleTestCase):
    @override_settings(GIGACHAT_CA_FILE="")
    @patch("analysis.gigachat.build_opener")
    def test_invalid_http_body_retried_only_for_completion(self, build_opener):
        read = build_opener.return_value.open.return_value.__enter__.return_value.read
        token = json.dumps({"access_token": "private-fixture", "expires_at": int(time.time()) + 600})
        read.side_effect = ["bad-auth-body", token, "bad-model-body", '{"choices": []}']
        with patch("analysis.services.client", GigaChatClient()), self.assertLogs("analysis.services") as logs:
            with self.assertRaises(GigaChatError):
                match_documents(MatchingRetryTests.documents)
            self.assertEqual(read.call_count, 1)
            with self.assertRaises(GigaChatError):
                match_documents(MatchingRetryTests.documents)
        self.assertEqual(read.call_count, 4)
        self.assertEqual([record.getMessage() for record in logs.records], [
            "stage=extraction attempt=1 reason=response http=None retry=False",
            "stage=extraction attempt=1 reason=completion_json retry=True",
            "stage=extraction attempt=2 reason=completion_schema retry=False",
        ])

    @override_settings(GIGACHAT_CA_FILE="")
    @patch("analysis.gigachat.build_opener")
    def test_transport_maps_http_tls_and_network_errors(self, build_opener):
        opener = build_opener.return_value
        cases = (
            (HTTPError(OAUTH_URL, 402, "Payment Required", {}, None), "quota"),
            (HTTPError(OAUTH_URL, 429, "Rate Limit", {}, None), "limit"),
            (HTTPError(OAUTH_URL, 401, "Unauthorized", {}, None), "authorization"),
            (URLError(ssl.SSLCertVerificationError()), "tls"),
            (URLError(TimeoutError()), "timeout"),
            (URLError("offline"), "network"),
        )
        for exception, code in cases:
            with self.subTest(code=code):
                opener.open.side_effect = exception
                with self.assertRaises(GigaChatError) as caught:
                    GigaChatClient().complete("test", {})
                self.assertEqual(caught.exception.code, code)

    @patch.object(GigaChatClient, "_request")
    def test_token_reused_and_refreshed_once_after_401(self, request):
        expiry = int((time.time() + 1800) * 1000)
        answer = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}
        request.side_effect = [
            {"access_token": "fixture-token-1", "expires_at": expiry}, answer,
            GigaChatError("authorization", 401),
            {"access_token": "fixture-token-2", "expires_at": expiry}, answer,
        ]
        client = GigaChatClient()
        self.assertEqual(client.complete("test", {"resume_text": RESUME}), "{}")
        self.assertEqual(client.complete("test", {"resume_text": RESUME}), "{}")
        self.assertEqual([call.args[0] for call in request.call_args_list],
                         [OAUTH_URL, COMPLETIONS_URL, COMPLETIONS_URL, OAUTH_URL, COMPLETIONS_URL])
        request_body = json.loads(request.call_args.kwargs["data"])
        self.assertEqual(request_body["messages"][0]["role"], "system")
        self.assertEqual(json.loads(request_body["messages"][1]["content"]), {"resume_text": RESUME})

    @patch.object(GigaChatClient, "_request")
    def test_rejects_truncated_completion_and_refreshes_expiring_token(self, request):
        request.side_effect = [
            {"access_token": "fixture-token", "expires_at": int(time.time() + 1800)},
            {"choices": [{"message": {"content": "{}"}, "finish_reason": "length"}]},
        ]
        client = GigaChatClient()
        client._token = "fixture-expiring-token"
        client._expires_at = time.time() + 10
        with self.assertRaises(GigaChatError):
            client.complete("test", {})
        self.assertEqual(request.call_args_list[0].args[0], OAUTH_URL)
