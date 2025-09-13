from djoser.serializers import UserSerializer as BaseUserSerializer
from .models import CustomUser

class CustomUserWithStaffSerializer(BaseUserSerializer):
    class Meta(BaseUserSerializer.Meta):
        model = CustomUser
        fields = BaseUserSerializer.Meta.fields + ('is_staff',)
