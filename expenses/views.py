import csv
from calendar import month_name
from datetime import date
from decimal import Decimal

from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Sum
from django.db.models.deletion import ProtectedError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, DeleteView, ListView, UpdateView

from .forms import CategoryForm, ExpenseForm
from .models import Category, Expense


def _parse_month_year(month_value, year_value):
    month = None
    year = None
    try:
        parsed_month = int(month_value)
        if 1 <= parsed_month <= 12:
            month = parsed_month
    except (TypeError, ValueError):
        pass
    try:
        parsed_year = int(year_value)
        if 1 <= parsed_year <= 9999:
            year = parsed_year
    except (TypeError, ValueError):
        pass
    return month, year


def _parse_month(value, default):
    try:
        year_value, month_value = value.split('-')
        return date(int(year_value), int(month_value), 1)
    except (AttributeError, TypeError, ValueError):
        return default.replace(day=1)


def _filtered_expenses(user, params):
    queryset = Expense.objects.filter(user=user).select_related('category')
    month, year = _parse_month_year(params.get('month'), params.get('year'))
    if month is not None:
        queryset = queryset.filter(date__month=month)
    if year is not None:
        queryset = queryset.filter(date__year=year)

    categories = Category.objects.filter(user=user)
    category_id = params.get('category', '')
    if category_id.isdecimal() and categories.filter(pk=category_id).exists():
        queryset = queryset.filter(category_id=category_id)
    else:
        category_id = ''

    search = params.get('search', '').strip()
    if search:
        queryset = queryset.filter(note__icontains=search)

    selected_filters = {
        'month': params.get('month', ''),
        'year': params.get('year', ''),
        'category': category_id,
        'search': search,
    }
    return queryset, categories, selected_filters


def _escape_csv_text(value):
    if value.startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def signup(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('dashboard')
    else:
        form = UserCreationForm()
    return render(request, 'registration/signup.html', {'form': form})


@login_required
def dashboard(request):
    today = timezone.localdate()
    selected_month = _parse_month(request.GET.get('month'), today)
    if today.month == 1:
        last_month = date(today.year - 1, 12, 1)
    else:
        last_month = date(today.year, today.month - 1, 1)

    user_expenses = Expense.objects.filter(user=request.user)
    current_month_total = user_expenses.filter(
        date__year=today.year,
        date__month=today.month,
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    last_month_total = user_expenses.filter(
        date__year=last_month.year,
        date__month=last_month.month,
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    selected_month_expenses = user_expenses.filter(
        date__year=selected_month.year,
        date__month=selected_month.month,
    )
    selected_month_total = selected_month_expenses.aggregate(
        total=Sum('amount')
    )['total'] or Decimal('0.00')
    category_spending = list(
        selected_month_expenses
        .values("category__name")
        .annotate(total=Sum("amount"))
        .order_by("-total")
    )
    for item in category_spending:
        item['percentage'] = (
            (item['total'] / selected_month_total * Decimal('100')).quantize(Decimal('0.1'))
            if selected_month_total
            else Decimal('0.0')
        )

    context = {
        'current_month_total': current_month_total,
        'last_month_total': last_month_total,
        'month_difference': current_month_total - last_month_total,
        'selected_month': selected_month,
        'selected_month_total': selected_month_total,
        'category_spending': category_spending,
        'chart_data': {
            'labels': [item['category__name'] for item in category_spending],
            'values': [float(item['total']) for item in category_spending],
        },
        'recent_expenses': user_expenses.select_related('category').order_by(
            '-date', '-created_at'
        )[:5],
    }
    return render(request, 'dashboard.html', context)


class ExpenseListView(LoginRequiredMixin, ListView):
    model = Expense
    template_name = 'expenses/expense_list.html'
    context_object_name = 'expenses'
    paginate_by = 10

    def get_queryset(self):
        queryset, self.categories, self.selected_filters = _filtered_expenses(
            self.request.user,
            self.request.GET,
        )
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filtered_total'] = (
            self.object_list.aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        )
        context['categories'] = self.categories
        context['month_choices'] = [
            (month, month_name[month]) for month in range(1, 13)
        ]
        context.update(self.selected_filters)
        query_params = self.request.GET.copy()
        query_params.pop('page', None)
        context['filter_query'] = query_params.urlencode()
        return context


class ExpenseCSVExportView(LoginRequiredMixin, View):
    def get(self, request, *args, **kwargs):
        queryset, _, _ = _filtered_expenses(request.user, request.GET)
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = (
            f'attachment; filename="expenses-{timezone.localdate():%Y-%m-%d}.csv"'
        )
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow(['Date', 'Category', 'Amount', 'Note'])
        for expense in queryset:
            writer.writerow(
                [
                    expense.date.isoformat(),
                    _escape_csv_text(expense.category.name),
                    f'{expense.amount:.2f}',
                    _escape_csv_text(expense.note),
                ]
            )
        return response


class ExpenseCreateView(LoginRequiredMixin, CreateView):
    model = Expense
    form_class = ExpenseForm
    template_name = 'expenses/expense_form.html'
    success_url = reverse_lazy('expense_list')

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.instance.user = self.request.user
        return super().form_valid(form)


class ExpenseUpdateView(LoginRequiredMixin, UpdateView):
    model = Expense
    form_class = ExpenseForm
    template_name = 'expenses/expense_form.html'
    success_url = reverse_lazy('expense_list')

    def get_queryset(self):
        return Expense.objects.filter(user=self.request.user)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['user'] = self.request.user
        return kwargs


class ExpenseDeleteView(LoginRequiredMixin, DeleteView):
    model = Expense
    template_name = 'expenses/expense_confirm_delete.html'
    success_url = reverse_lazy('expense_list')

    def get_queryset(self):
        return Expense.objects.filter(user=self.request.user)


class CategoryListView(LoginRequiredMixin, ListView):
    model = Category
    template_name = 'expenses/category_list.html'
    context_object_name = 'categories'

    def get_queryset(self):
        return Category.objects.filter(user=self.request.user)


class CategoryCreateView(LoginRequiredMixin, CreateView):
    model = Category
    form_class = CategoryForm
    template_name = 'expenses/category_form.html'
    success_url = reverse_lazy('category_list')

    def form_valid(self, form):
        form.instance.user = self.request.user
        return super().form_valid(form)


class CategoryUpdateView(LoginRequiredMixin, UpdateView):
    model = Category
    form_class = CategoryForm
    template_name = 'expenses/category_form.html'
    success_url = reverse_lazy('category_list')

    def get_queryset(self):
        return Category.objects.filter(user=self.request.user)


class CategoryDeleteView(LoginRequiredMixin, DeleteView):
    model = Category
    template_name = 'expenses/category_confirm_delete.html'
    success_url = reverse_lazy('category_list')

    def get_queryset(self):
        return Category.objects.filter(user=self.request.user)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['has_expenses'] = self.object.expense_set.exists()
        return context

    def post(self, request, *args, **kwargs):
        self.object = self.get_object()
        if self.object.expense_set.exists():
            return self.render_to_response(self.get_context_data(), status=409)
        try:
            return super().post(request, *args, **kwargs)
        except ProtectedError:
            self.object = self.get_object()
            return self.render_to_response(self.get_context_data(), status=409)
