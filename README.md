# GoInfi

College bus pass and route operations for an SNIST project expo organised by The Infinitix Club. Students and the transport desk share a Flask application and an InnoDB database. This is an independently developed project.

## Run on Windows

Install 64-bit Python 3.12 or 3.13 with the Python launcher, and install MySQL Community Server 8.0.16 or newer with the command-line client. Start the local MySQL service. Run these commands from the project folder in PowerShell.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"
mysql -u root -p
```

In MySQL, replace both password placeholders with different locally generated passwords before running the statements. The schema owner performs initialisation. The application uses the narrower account.

```sql
CREATE DATABASE goinfi CHARACTER SET utf8mb4;
CREATE USER 'goinfi_setup'@'localhost' IDENTIFIED BY 'replace-with-setup-password';
GRANT ALL ON goinfi.* TO 'goinfi_setup'@'localhost';
CREATE USER 'goinfi'@'localhost' IDENTIFIED BY 'replace-with-app-password';
GRANT SELECT, INSERT, UPDATE, DELETE ON goinfi.* TO 'goinfi'@'localhost';
exit
```

Edit the local `.env`. Set DB_HOST=localhost, DB_PORT=3306, DB_NAME=goinfi, the setup account and password, and SECRET_KEY to the generated key. Initialise the schema. Then change DB_USER and DB_PASSWORD in .env to the application account.

```powershell
.\.venv\Scripts\python setup_db.py init
```

Import the schedule, configure demo buses and create your transport administrator. The administrator command prompts for credentials privately. The optional students command seeds three fictional applications in distinct review states. Register a separate student through the website to demonstrate interactive sign-in.

```powershell
.\.venv\Scripts\python setup_db.py routes
.\.venv\Scripts\python setup_db.py demo
.\.venv\Scripts\python setup_db.py admin
.\.venv\Scripts\python setup_db.py students
.\.venv\Scripts\python setup_db.py gtfs
.\.venv\Scripts\python -m flask --app app run --host 127.0.0.1 --port 5000
```

Open **http://127.0.0.1:5000**. Use the same sign-in screen for both roles. Repeat imports preserve existing college schedule edits and operational history. Run the administrator command once per intended account. No deployment or external account is needed.

## Expo walkthrough

1. Register a student. Search the directory by route or boarding location, open the timetable and submit a boarding point.
2. Open the application in My requests, choose Proceed to Payment and submit a unique fictional reference. In a separate administrator session, open the request register and verify or reject the submitted demonstration reference.
3. Approve the application separately. Check route occupancy, open the student’s pass and print it. A full bus leaves the application awaiting approval.
4. Try a route change or renewal. The register retains the decision, timestamp, administrator and receipt. A cancellation releases the seat immediately.
5. Open Reports, select a report and export CSV or Excel.

## Data and operating assumptions

The college schedule intermediate is `data/college_routes.json`. Its arrays preserve the printed stop order. All routes arrive at 08:40. Uppal has no supplied via description. The unnumbered Pedda Amberpet line follows Hayatnagar Bus Stand. The source spells the route title Chaderghat TRPS and the first boarding point Chadarghat TRPS. Printed values and repeated pickup times are retained. No inferred coordinates are attached to college routes. TGSRTC reference stops have their own table and search.

EXPO buses, capacities, fares, students and receipts are fictional. Manual verification records a receipt. The project has no online payments, refunds, live tracking, SMS, ERP or biometric integration. Public registration trusts the student's identity for the expo.

One operational bus serves at most one route. A pass reserves a seat from its valid-from date through its expiry date, inclusive, using Indian local dates. Initial validity is PASS_DAYS (default 180). Renewal extends an active pass from its expiry, or an expired one from today after a fresh seat check. Transfers charge the positive difference between current configured fares. A cheaper transfer requires no payment. A pending application keeps its quoted fee. CAPACITY_WARNING defaults to 80 percent.

## Production and recovery

For the GitHub, Vercel and managed MySQL deployment, follow [the Vercel deployment guide](VERCEL_DEPLOYMENT.md). The Gunicorn command below applies to a standalone Linux host.

Use a Linux host with persistent MySQL, a private database connection and an HTTPS reverse proxy. Configure production secrets through the hosting environment. Set PRODUCTION=1 for secure session cookies. Keep SECRET_KEY persistent across restarts. Install the requirements in a Linux virtual environment, initialise with the setup account, and run with the restricted application credentials.

```sh
gunicorn --workers 2 --bind 127.0.0.1:8000 app:app
```

Keep the development server local. Provision institutional identity verification before admitting real students. Review demo fares, validity rules, retention and staff permissions with the department.

Use an appropriately privileged backup account. MySQL’s result-file option preserves the dump encoding on Windows.

```powershell
mysqldump -u backup_user -p --single-transaction --no-tablespaces --result-file=goinfi-backup.sql goinfi
mysql -u recovery_user -p goinfi_recovery
```

Create an empty recovery database first. In its MySQL prompt run `SOURCE C:/backups/goinfi-backup.sql` using the actual backup path. Check student counts, pass validity, linked receipts and route occupancy before switching application configuration. Protect backups and secrets outside the source tree.

## Verification

Create a separate `goinfi_test` database and grant a test-only account privileges on that database. In a separate PowerShell session override DB_NAME, DB_USER and DB_PASSWORD with the test values. The suite refuses other database names and production mode. Tests append synthetic test records. Use a fresh test database for a clean run.

```powershell
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python scripts/audit_gtfs.py
```

See CODE_GUIDE.md for the implementation walkthrough, DESIGN_SYSTEM.md for interface conventions, and TEST_REPORT.md for observed results.
