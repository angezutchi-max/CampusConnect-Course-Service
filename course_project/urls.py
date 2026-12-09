"""
Configuration racine des URLs pour le microservice course_project.
Auteur: Lauren (Membre 4)
Service des cours - CampusConnect
"""

from django.contrib import admin
from django.urls import path, include
from course_app.views import HealthCheckView
from course_app.swagger import SwaggerUiView, OpenApiJsonView

urlpatterns = [
    # Documentation Swagger UI
    path('swagger/', SwaggerUiView.as_view(), name='root-swagger'),
    path('docs/', SwaggerUiView.as_view(), name='root-docs'),
    path('openapi.json', OpenApiJsonView.as_view(), name='root-openapi-json'),

    # Endpoints de l'application
    path('admin/', admin.site.urls),
    path('api/courses/', include('course_app.urls')),
    path('health/', HealthCheckView.as_view(), name='root-health'),
    path('', SwaggerUiView.as_view(), name='root-home'),
]
