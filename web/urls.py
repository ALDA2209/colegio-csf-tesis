from django.urls import path
from . import views
from . import panel
from . import timbre

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('nosotros/', views.nosotros, name='nosotros'),
    path('programas/', views.programas, name='programas'),
    path('programas/cuna/', views.cuna, name='cuna'),
    path('programas/jardin3/', views.jardin3, name='jardin3'),
    path('programas/jardin4/', views.jardin4, name='jardin4'),
    path('programas/jardin5/', views.jardin5, name='jardin5'),
    path('galeria/', views.galeria, name='galeria'),
    path('docentes/', views.docentes, name='docentes'),
    path('contacto/', views.contacto, name='contacto'),
    path('registro/', views.registro, name='registro'),
    path('confirmar-correo/<str:token>/', views.confirmar_correo_vista, name='confirmar_correo'),
    path('health/', views.health, name='health'),

    path('panel/login/', panel.panel_login, name='panel_login'),
    path('panel/logout/', panel.panel_logout, name='panel_logout'),
    path('panel/', panel.panel_inicio, name='panel_inicio'),
    path('panel/solicitudes/<str:solicitud_id>/atender/', panel.panel_marcar_atendida, name='panel_marcar_atendida'),
    path('panel/personal/<str:usuario_id>/aprobar/', panel.panel_aprobar_personal, name='panel_aprobar_personal'),

    path('api/timbre/horarios/', timbre.api_horarios, name='api_horarios'),
    path('api/timbre/eventos/', timbre.api_eventos, name='api_eventos'),
]
