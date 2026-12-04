# Expense Tracker

A Django web app for managing personal expenses. Sign in to organize spending by category, review monthly trends, and export filtered records to CSV.

## Features

- User sign-up, login, and logout
- Per-user expense categories and expense records
- Expense filtering by month, year, category, and note
- Dashboard with monthly totals, category breakdown, and a Chart.js chart
- Filter-aware CSV export with spreadsheet formula injection protection
- Optional demo data command for reviewers

## Tech stack

- Python 3.14
- Django 6.1
- SQLite for local development
- HTML, CSS, and Chart.js 4.4.7

## Run locally on Windows

Open PowerShell in the repository folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Settings read from the process environment. For local development, the built-in defaults are suitable; to set them explicitly in this PowerShell session:

```powershell
$env:SECRET_KEY = (python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())")
$env:DEBUG = "True"
$env:ALLOWED_HOSTS = "localhost,127.0.0.1,[::1]"
$env:CSRF_TRUSTED_ORIGINS = ""
```

Initialize the database and create an administrator:

```powershell
python manage.py migrate
python manage.py createsuperuser
```

Optionally add a demo account and sample expenses. The command does not run automatically; it prints a generated password when it creates the account:

```powershell
python manage.py seed_demo
```

Start the local server:

```powershell
python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

## Tests

```powershell
python manage.py test
```

To measure app coverage, install development dependencies and run:

```powershell
python -m pip install -r requirements-dev.txt
python -m coverage run --source=expenses manage.py test
python -m coverage report -m
```

## Security notes

- Expense and category views scope database queries to the signed-in user; forms only offer that user's categories.
- Django CSRF middleware protects state-changing forms, including logout and delete operations.
- CSV export is login-protected, user-scoped, and escapes category and note values that begin with spreadsheet formula characters.
- Configure a unique `SECRET_KEY`, `DEBUG=False`, and appropriate `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` before deployment. The local secret fallback is for development only.
- Do not use the demo account or SQLite development setup as a production deployment strategy.

## Screenshots and live app

- **Dashboard:** _Add screenshot here._
- **Expense list:** _Add screenshot here._
- **Live app:** _Add deployment URL here._
