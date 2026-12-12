# FreshSpace Laundry

A Flask and SQLite app for requesting and tracking laundry orders.

## Setup on Windows

Open PowerShell in the folder containing app.py. With Python 3.10 or later installed, run:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app app run --host 127.0.0.1 --port 5055
```

Open http://127.0.0.1:5055 and keep PowerShell open. Bootstrap and Open-Meteo require internet access.

## Pages

- Home introduces the shop.
- Services shows prices from SQLite.
- Request saves a new order and displays its order number.
- Track order checks both the order number and the matching email.
- Local forecast uses Open-Meteo for East Haven, Connecticut.
- Admin updates order statuses. JavaScript filters the order list by status.

For this local classroom demo, the admin password is freshspace-demo. Use fictional names and email addresses when creating orders.

## Database

freshspace.db contains demo data. schema.sql defines customers, services, and orders. Each table has an id primary key. Each order uses customer_id and service_id as foreign keys to its customer and service.

## Walkthrough

[Watch the FreshSpace Laundry walkthrough](https://1drv.ms/v/c/cd02910de010cec7/IQB41wwPdGSEQLkcLMEGI7rSAdUFe75URScOTstgR0hYHwY?e=JTyNjt)
