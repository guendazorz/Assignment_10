from django.urls import path
from . import views

urlpatterns = [
    path('', views.continent_view, name='continent_form'),
    path('results/<str:continent>/', views.search_results_view, name='search_results'),
    path('history/', views.history_view, name='history'),
]
