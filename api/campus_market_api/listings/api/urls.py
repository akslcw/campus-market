from __future__ import annotations

from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import CategoryListView
from .views import ListingViewSet
from .views import MyFavoritesView
from .views import MyListingsView

app_name = "listings"

router = SimpleRouter()
router.register("listings", ListingViewSet, basename="listing")

urlpatterns = [
    path("categories/", CategoryListView.as_view(), name="category-list"),
    path("mine/listings/", MyListingsView.as_view(), name="my-listings"),
    path("favorites/", MyFavoritesView.as_view(), name="my-favorites"),
    *router.urls,
]
