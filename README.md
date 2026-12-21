# api автосервиса

серверная часть для автосервиса на django rest framework и mysql

## что умеет

- CSV-отчёт по записям: `GET /api/appointments/export-csv/` доступен сотрудникам и администраторам; поддерживаются параметры `date_from` и `date_to` в формате `YYYY-MM-DD` (например, `/api/appointments/export-csv/?date_from=2023-10-01&date_to=2023-10-31`)
- регистрация и вход по jwt токенам (`/api/auth/register/` и `/api/auth/token/`)
- три роли: `client` `staff` `admin`
- добавление машин услуг механиков и записей на ремонт
- смена статусов записи (`created` `confirmed` `completed` `cancelled`)
- журнал действий пользователей (`/api/logs/`)
- просмотр списка пользователей для администраторов (`/api/users/`)
- фильтрация записей по датам: `GET /api/appointments/?date_from=2023-10-01&date_to=2023-10-31`

## как запустить

1. скачать проект и открыть папку:

```powershell
git clone [https://github.com/abbasovd11-hub/ai-development.git](https://github.com/abbasovd11-hub/ai-development.git)
cd ai-development
```

2. создать виртуальное окружение и включить его:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

3. установить библиотеки:

```powershell
pip install -r requirements.txt
```

4. скопировать `.env.example` в `.env` и вписать настройки базы mysql

5. создать таблицы в базе и админа:

```powershell
python manage.py migrate
python manage.py createsuperuser
```

6. запустить сервер:

```powershell
python manage.py runserver
```

после запуска api работает по адресу `http://127.0.0.1:8000/api/` админка по адресу `http://127.0.0.1:8000/admin/`

## тестовые аккаунты

- **admin**: `admin` / `123123123` (полный доступ и просмотр `/api/logs/`)
- **client**: создается через `POST /api/auth/register/` (свои машины и записи)
- **staff**: выдается через админку в профиле пользователя (услуги механики и статусы)
