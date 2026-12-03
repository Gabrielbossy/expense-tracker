from django.contrib.auth.models import User
from django.test import TestCase


class AuthenticationTests(TestCase):
    def test_signup_creates_user_and_logs_them_in(self):
        response = self.client.post(
            '/signup/',
            {
                'username': 'newuser',
                'password1': 'Secure-test-passphrase-348!',
                'password2': 'Secure-test-passphrase-348!',
            },
        )

        self.assertRedirects(response, '/')
        self.assertTrue(User.objects.filter(username='newuser').exists())
        self.assertEqual(int(self.client.session['_auth_user_id']), User.objects.get(username='newuser').pk)

    def test_login_works(self):
        User.objects.create_user(username='existinguser', password='Secure-test-passphrase-348!')

        response = self.client.post(
            '/accounts/login/',
            {'username': 'existinguser', 'password': 'Secure-test-passphrase-348!'},
        )

        self.assertRedirects(response, '/')
        self.assertEqual(response.wsgi_request.user.username, 'existinguser')

    def test_dashboard_redirects_anonymous_users_to_login(self):
        response = self.client.get('/')

        self.assertRedirects(response, '/accounts/login/?next=/')
