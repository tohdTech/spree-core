from django.db import models
from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.contrib.auth.models import AbstractUser, BaseUserManager

class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError('The Email field must be set')
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields['is_staff'] = True
        extra_fields['is_superuser'] = True
        user = self.create_user(email, password, **extra_fields)
        if not user.is_staff:
            raise ValueError('Superuser must have is_staff=True.')
        if not user.is_superuser:
            raise ValueError('Superuser must have is_superuser=True.')
        return user

class CustomUser(AbstractUser):
    username = None
    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=30, blank=True)
    last_name = models.CharField(max_length=30, blank=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    objects = CustomUserManager()

    def __str__(self):
        return self.email
from django.dispatch import receiver
# from django.core.mail import send_mail
# from django.conf import settings
# Create your models here.


User = get_user_model()

class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)  # Changed to OneToOneField
    telephone = models.CharField(max_length=100, blank=True, null=False)
    location = models.CharField(max_length=100, blank=True, null=False)

    def __str__(self):
        return f"{self.user.email}'s Profile"  

