import csv
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import ExpenseForm
from .models import Category, Expense


class DemoSeedCommandTests(TestCase):
    def test_seed_demo_creates_sample_data_once(self):
        output = StringIO()
        call_command('seed_demo', stdout=output)
        demo_user = User.objects.get(username='demo')
        generated_password = output.getvalue().split(
            'Demo password (shown only once): ',
            1,
        )[1].strip()

        self.assertTrue(demo_user.check_password(generated_password))
        self.assertEqual(Category.objects.filter(user=demo_user).count(), 3)
        self.assertEqual(Expense.objects.filter(user=demo_user).count(), 12)

        call_command('seed_demo', stdout=StringIO())

        self.assertEqual(Category.objects.filter(user=demo_user).count(), 3)
        self.assertEqual(Expense.objects.filter(user=demo_user).count(), 12)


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

    def test_logout_ends_the_user_session(self):
        user = User.objects.create_user(username='logoutuser', password='test-password')
        self.client.force_login(user)

        response = self.client.post(reverse('logout'))

        self.assertRedirects(response, reverse('login'))
        self.assertNotIn('_auth_user_id', self.client.session)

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

    def test_user_cannot_edit_or_delete_another_users_category(self):
        edit_response = self.client.get(
            reverse('category_update', args=[self.other_category.pk])
        )
        delete_response = self.client.post(
            reverse('category_delete', args=[self.other_category.pk])
        )

        self.assertEqual(edit_response.status_code, 404)
        self.assertEqual(delete_response.status_code, 404)
        self.assertTrue(Category.objects.filter(pk=self.other_category.pk).exists())

    def test_expense_and_category_pages_require_login(self):
        anonymous_client = Client()
        protected_pages = [
            reverse('dashboard'),
            reverse('expense_list'),
            reverse('expense_create'),
            reverse('expense_update', args=[self.expense.pk]),
            reverse('expense_delete', args=[self.expense.pk]),
            reverse('expense_export_csv'),
            reverse('category_list'),
            reverse('category_create'),
            reverse('category_update', args=[self.category.pk]),
            reverse('category_delete', args=[self.category.pk]),
        ]

        for path in protected_pages:
            with self.subTest(path=path):
                response = anonymous_client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertTrue(response.url.startswith(reverse('login')))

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

    def test_model_rejects_zero_and_negative_amounts(self):
        for amount in (Decimal('0.00'), Decimal('-0.01')):
            with self.subTest(amount=amount):
                expense = Expense(
                    user=self.user,
                    category=self.category,
                    amount=amount,
                )
                with self.assertRaises(ValidationError):
                    expense.full_clean()

    def test_category_name_is_unique_per_user(self):
        duplicate = Category(user=self.user, name='Food')

        with self.assertRaises(ValidationError):
            duplicate.full_clean()

        same_name_for_other_user = Category(user=self.other_user, name='Food')
        same_name_for_other_user.full_clean()

    def test_category_with_expenses_cannot_be_deleted(self):
        with self.assertRaises(ProtectedError):
            self.category.delete()

        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())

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
            empty_month = date(today.year + 1, 1, 1)
        else:
            empty_month = date(today.year, today.month + 1, 1)

        response = self.client.get(
            reverse('dashboard'),
            {'month': empty_month.strftime('%Y-%m')},
        )

        self.assertEqual(response.context['selected_month_total'], Decimal('0.00'))
        self.assertContains(response, 'No spending recorded for this month yet.')

    def test_csv_requires_login(self):
        response = Client().get(reverse('expense_export_csv'))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith(reverse('login')))

    def test_csv_has_expected_headers_bom_and_format(self):
        response = self.client.get(reverse('expense_export_csv'))
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))

        self.assertTrue(response['Content-Type'].startswith('text/csv'))
        self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
        self.assertIn(
            f'expenses-{timezone.localdate():%Y-%m-%d}.csv',
            response['Content-Disposition'],
        )
        self.assertEqual(rows[0], ['Date', 'Category', 'Amount', 'Note'])
        self.assertEqual(rows[1], [self.expense.date.isoformat(), 'Food', '12.50', 'Lunch'])

    def test_csv_contains_only_current_users_expenses(self):
        response = self.client.get(reverse('expense_export_csv'))
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        notes = [row[3] for row in rows[1:]]

        self.assertIn('Lunch', notes)
        self.assertNotIn('Taxi', notes)

    def test_csv_respects_expense_filters(self):
        today = timezone.localdate()
        other_category = Category.objects.create(user=self.user, name='Home')
        Expense.objects.create(
            user=self.user,
            category=self.category,
            amount='4.00',
            date=today,
            note='Lunch later',
        )
        Expense.objects.create(
            user=self.user,
            category=other_category,
            amount='5.00',
            date=today,
            note='Lunch at home',
        )
        response = self.client.get(
            reverse('expense_export_csv'),
            {
                'month': today.month,
                'year': today.year,
                'category': self.category.pk,
                'search': 'Lunch',
            },
        )
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))

        self.assertCountEqual([row[3] for row in rows[1:]], ['Lunch', 'Lunch later'])

    def test_csv_escapes_formula_prefix_in_note(self):
        self.expense.note = '=1+1'
        self.expense.save(update_fields=['note'])

        response = self.client.get(reverse('expense_export_csv'))
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))

        self.assertEqual(rows[1][3], "'=1+1")

