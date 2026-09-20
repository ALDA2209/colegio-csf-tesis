from django.urls import path
from . import views
from . import panel
from . import panel_alumnos
from . import timbre
from . import movil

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
    path('panel/timbre/', panel.panel_timbre, name='panel_timbre'),
    path('panel/timbre/tocar/<str:tipo>/', panel.panel_tocar_timbre, name='panel_tocar_timbre'),
    path('panel/solicitudes/<str:solicitud_id>/atender/', panel.panel_marcar_atendida, name='panel_marcar_atendida'),
    path('panel/registros/<str:usuario_id>/aprobar/', panel.panel_aprobar_registro, name='panel_aprobar_registro'),
    path('panel/registros/<str:usuario_id>/rechazar/', panel.panel_rechazar_registro, name='panel_rechazar_registro'),
    path('panel/mis-hijos/', panel_alumnos.panel_mis_hijos, name='panel_mis_hijos'),
    path('panel/alumnos/', panel_alumnos.panel_alumnos, name='panel_alumnos'),
    path('panel/alumnos/<str:alumno_id>/aprobar/', panel_alumnos.panel_aprobar_alumno, name='panel_aprobar_alumno'),
    path('panel/alumnos/<str:alumno_id>/rechazar/', panel_alumnos.panel_rechazar_alumno, name='panel_rechazar_alumno'),
    path('panel/alumnos/<str:alumno_id>/editar/', panel_alumnos.panel_editar_alumno, name='panel_editar_alumno'),
    path('panel/alumnos/<str:alumno_id>/eliminar/', panel_alumnos.panel_eliminar_alumno, name='panel_eliminar_alumno'),
    path('panel/alumnos/eventos/<str:evento_id>/editar/', panel_alumnos.panel_editar_evento_alumno, name='panel_editar_evento_alumno'),
    path('panel/alumnos/eventos/<str:evento_id>/eliminar/', panel_alumnos.panel_eliminar_evento_alumno, name='panel_eliminar_evento_alumno'),
    path('api/timbre/horarios/', timbre.api_horarios, name='api_horarios'),
    path('api/timbre/eventos/', timbre.api_eventos, name='api_eventos'),
    path('api/movil/login/', movil.api_movil_login, name='api_movil_login'),
    path('api/movil/logout/', movil.api_movil_logout, name='api_movil_logout'),
    path('api/movil/perfil/', movil.api_movil_perfil, name='api_movil_perfil'),
    path('api/movil/dashboard/', movil.api_movil_dashboard, name='api_movil_dashboard'),
    path('api/movil/alumnos/', movil.api_movil_alumnos, name='api_movil_alumnos'),
    path('api/movil/alumnos/<str:alumno_id>/marcar/', movil.api_movil_marcar_evento_alumno, name='api_movil_marcar_evento_alumno'),
    path('api/movil/estadisticas/resumen/', movil.api_movil_estadisticas_resumen, name='api_movil_estadisticas_resumen'),
    path('api/movil/fcm-token/', movil.api_movil_guardar_token_fcm, name='api_movil_guardar_token_fcm'),
    path('api/movil/chatbot/', movil.api_movil_chatbot, name='api_movil_chatbot'),
]