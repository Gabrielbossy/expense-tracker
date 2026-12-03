from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import ExpenseForm
from .models import Category, Expense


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


class ExpenseAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='test-password')
        self.other_user = User.objects.create_user(username='other', password='test-password')
        self.category = Category.objects.create(user=self.user, name='Food')
        self.other_category = Category.objects.create(user=self.other_user, name='Travel')
        self.expense = Expense.objects.create(
            user=self.user,
            category=self.category,
            amount='12.50',
            note='Lunch',
        )
        self.other_expense = Expense.objects.create(
            user=self.other_user,
            category=self.other_category,
            amount='25.00',
            note='Taxi',
        )
        self.client.force_login(self.user)

    def test_expense_list_only_shows_current_users_expenses(self):
        response = self.client.get(reverse('expense_list'))

        self.assertContains(response, 'Lunch')
        self.assertNotContains(response, 'Taxi')

    def test_user_cannot_edit_or_delete_another_users_expense(self):
        edit_response = self.client.get(
            reverse('expense_update', args=[self.other_expense.pk])
        )
        delete_response = self.client.post(
            reverse('expense_delete', args=[self.other_expense.pk])
        )

        self.assertEqual(edit_response.status_code, 404)
        self.assertEqual(delete_response.status_code, 404)
        self.assertTrue(Expense.objects.filter(pk=self.other_expense.pk).exists())

    def test_expense_form_rejects_zero_and_negative_amounts(self):
        for amount in ('0', '-1.00'):
            with self.subTest(amount=amount):
                form = ExpenseForm(
                    data={
                        'category': self.category.pk,
                        'amount': amount,
                        'date': '2026-12-03',
                        'note': '',
                    },
                    user=self.user,
                )
                self.assertFalse(form.is_valid())
                self.assertIn('amount', form.errors)

    def test_expense_create_sets_user_from_request(self):
        response = self.client.post(
            reverse('expense_create'),
            {
                'category': self.category.pk,
                'amount': '7.25',
                'date': '2026-12-03',
                'note': 'Coffee',
                'user': self.other_user.pk,
            },
        )

        self.assertRedirects(response, reverse('expense_list'))
        created = Expense.objects.get(note='Coffee')
        self.assertEqual(created.user, self.user)
        self.assertEqual(created.category, self.category)

    def test_expense_form_only_lists_current_users_categories(self):
        form = ExpenseForm(user=self.user)

        self.assertQuerySetEqual(form.fields['category'].queryset, [self.category])

    def test_used_category_cannot_be_deleted(self):
        response = self.client.post(reverse('category_delete', args=[self.category.pk]))

        self.assertEqual(response.status_code, 409)
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

    def test_expense_filters_only_return_matching_user_expenses(self):
        today = timezone.localdate()
        another_category = Category.objects.create(user=self.user, name='Home')
        Expense.objects.create(
            user=self.user,
            category=another_category,
            amount='3.25',
            date=today,
            note='Groceries',
        )

        response = self.client.get(
            reverse('expense_list'),
            {
                'month': today.month,
                'year': today.year,
                'category': another_category.pk,
                'search': 'groceries',
            },
        )

        self.assertContains(response, 'Groceries')
        self.assertNotContains(response, 'Lunch')
        self.assertNotContains(response, 'Taxi')
        self.assertEqual(response.context['filtered_total'], Decimal('3.25'))

    def test_pagination_keeps_search_filter(self):
        for index in range(11):
            Expense.objects.create(
                user=self.user,
                category=self.category,
                amount='1.00',
                note=f'Batch {index:02}',
            )

        response = self.client.get(reverse('expense_list'), {'search': 'Batch'})

        self.assertEqual(response.context['page_obj'].paginator.per_page, 10)
        self.assertContains(response, 'search=Batch&amp;page=2')
        self.assertContains(response, 'Batch 00')
        self.assertNotContains(response, 'Batch 10')

    def test_dashboard_monthly_totals_and_category_shares(self):
        today = timezone.localdate()
        previous_month = today.replace(day=1) - timedelta(days=1)
        transport = Category.objects.create(user=self.user, name='Transport')
        Expense.objects.create(
            user=self.user,
            category=self.category,
            amount='7.50',
            date=today,
        )
        Expense.objects.create(
            user=self.user,
            category=transport,
            amount='5.00',
            date=today,
        )
        Expense.objects.create(
            user=self.user,
            category=self.category,
            amount='3.00',
            date=previous_month,
        )

        response = self.client.get(reverse('dashboard'))

        self.assertEqual(response.context['current_month_total'], Decimal('25.00'))
        self.assertEqual(response.context['last_month_total'], Decimal('3.00'))
        self.assertEqual(response.context['month_difference'], Decimal('22.00'))
        self.assertEqual(response.context['selected_month_total'], Decimal('25.00'))
        self.assertEqual(response.context['category_spending'][0]['category__name'], 'Food')
        self.assertEqual(response.context['category_spending'][0]['percentage'], Decimal('80.0'))

    def test_dashboard_only_shows_current_users_data(self):
        response = self.client.get(reverse('dashboard'))

        self.assertContains(response, 'Lunch')
        self.assertNotContains(response, 'Taxi')
        self.assertNotContains(response, 'Travel')

    def test_dashboard_handles_month_without_expenses(self):
        today = timezone.localdate()
        if today.month == 12:
            empty_month = today.replace(year=today.year + 1, month=1)
        else:
            empty_month = today.replace(month=today.month + 1)

        response = self.client.get(
            reverse('dashboard'),
            {'month': empty_month.strftime('%Y-%m')},
        )

        self.assertEqual(response.context['selected_month_total'], Decimal('0.00'))
        self.assertContains(response, 'No spending recorded for this month yet.')

