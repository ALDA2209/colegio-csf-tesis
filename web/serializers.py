from rest_framework import serializers
from .models import Solicitud

class SolicitudSerializer(serializers.ModelSerializer):
    asunto_display = serializers.CharField(source='get_asunto_display', read_only=True)

    class Meta:
        model = Solicitud
        fields = [
            'id', 'nombre', 'apellido', 'email', 'telefono', 'nombre_nino',
            'edad', 'asunto', 'asunto_display', 'mensaje', 'fecha_creacion', 'atendida',
        ]
        read_only_fields = ['id', 'fecha_creacion']
