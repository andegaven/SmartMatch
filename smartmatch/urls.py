from django.urls import include, path

from analysis.views import switch_mode, workspace

urlpatterns = [
    path("", workspace, name="workspace"),
    path("mode/", switch_mode, name="switch_mode"),
    path("accounts/", include("accounts.urls")),
    path("history/", include("results.urls")),
]

handler400 = "smartmatch.views.bad_request"
handler404 = "smartmatch.views.page_not_found"
handler500 = "smartmatch.views.server_error"
