from __future__ import annotations

from rest_framework.routers import SimpleRouter

from .views import UploadViewSet

app_name = "uploads"

router = SimpleRouter()
router.register("uploads", UploadViewSet, basename="upload")

urlpatterns = router.urls
