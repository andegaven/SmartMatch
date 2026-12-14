from django.shortcuts import render


def csrf_failure(request, reason=""):
    return render(request, "error.html", {"heading": "Запрос отклонён", "description": "Обновите страницу и повторите действие."}, status=403)


def bad_request(request, exception):
    return render(request, "error.html", {"heading": "Некорректный запрос"}, status=400)


def page_not_found(request, exception):
    return render(request, "error.html", {"heading": "Страница не найдена"}, status=404)


def server_error(request):
    return render(request, "error.html", {"heading": "Внутренняя ошибка сервиса"}, status=500)
