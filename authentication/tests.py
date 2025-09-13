from django.test import TestCase
from django.contrib.auth.models import User
from django.urls import reverse

class UserCreationAndAuthenticationTests(TestCase):
    def test_user_creation(self):
        """
        Test that a user can be created successfully.
        """
        user = User.objects.create_user(username='testuser', password='testpassword', email='testuser@example.com')
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(user.username, 'testuser')
        self.assertTrue(user.check_password('testpassword'))

    def test_user_authentication(self):
        """
        Test that a user can authenticate with valid credentials.
        """
        User.objects.create_user(username='testuser', password='testpassword')
        login = self.client.login(username='testuser', password='testpassword')
        self.assertTrue(login)

    def test_user_creation_sends_email(self):
        """
        Test that creating a user triggers an email notification.
        """
        with self.settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend'):
            user = User.objects.create_user(username='testuser', password='testpassword', email='testuser@example.com')
            self.assertEqual(len(mail.outbox), 1)
            self.assertEqual(mail.outbox[0].subject, 'Welcome to Incorpo Africa!')
            self.assertIn('Hi testuser, your account has been successfully created.', mail.outbox[0].body)
            self.assertEqual(mail.outbox[0].to, [user.email])