import secrets
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from expenses.models import Category, Expense


class Command(BaseCommand):
    help = 'Create a demo account with sample categories and expenses.'

    def handle(self, *args, **options):
        user_model = get_user_model()
        username = 'demo'
        password = secrets.token_urlsafe(18)
        user, created = user_model.objects.get_or_create(
            username=username,
            defaults={'email': 'demo@example.invalid'},
        )
        if created:
            user.set_password(password)
            user.save(update_fields=['password'])
        else:
            password = None

        categories = {
            name: Category.objects.get_or_create(user=user, name=name)[0]
            for name in ('Food', 'Transport', 'Utilities')
        }
        today = timezone.localdate()
        samples = (
            ('Food', Decimal('42.50'), 'Groceries'),
            ('Transport', Decimal('18.00'), 'Transit pass'),
            ('Utilities', Decimal('65.25'), 'Monthly bill'),
        )
        for month_offset in range(4):
            expense_date = self._month_date(today, month_offset)
            for category_name, amount, note in samples:
                Expense.objects.get_or_create(
                    user=user,
                    category=categories[category_name],
                    date=expense_date,
                    note=note,
                    defaults={'amount': amount},
                )

        self.stdout.write(self.style.SUCCESS('Demo data is ready for username "demo".'))
        if password:
            self.stdout.write(f'Demo password (shown only once): {password}')
        else:
            self.stdout.write('The demo account already existed; its password was not changed.')

    @staticmethod
    def _month_date(today, month_offset):
        month_index = today.year * 12 + today.month - 1 - month_offset
        year, month = divmod(month_index, 12)
        return date(year, month + 1, min(today.day, 28))
