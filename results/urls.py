from django.urls import path

from . import views

urlpatterns = [
    path("", views.history, name="history"),
    path("<int:pk>/", views.detail, name="result_detail"),
    path("<int:pk>/delete/", views.delete, name="result_delete"),
]
