# Deploy GoInfi for the college expo

The Vercel function runs Flask. MySQL stores accounts, payment references, allocations, audit events and rate limits. Use a fresh database for the expo and fictional identities for every demonstration. The supplied college schedule is the source of route names and times.

## Readiness checks

| Area | Finding |
| --- | --- |
| Entrypoint and routing | The root app.py exports Flask's WSGI application. Existing GET and POST routes use the Flask preset directly. The deployment configuration contains one function-bundle exclusion rule. |
| Assets and templates | Four frontend assets moved to public/static. Their browser URLs stay under /static. The function reads Jinja templates from templates/. |
| Size and storage | The downloaded Python 3.13 Linux x86-64 dependency wheels contained about 166.6 MB uncompressed. This estimate excludes the platform wrapper and final build tracing. The actual function size appears in Vercel's build output. Reports use in-memory buffers and operational data lives in MySQL. |
| Security | Werkzeug hashes passwords. MySQL supplies the current role and student ownership on protected requests. Mutating forms require session-bound CSRF tokens. Jinja escapes user input and SQL binds request values. Sessions use one shared signing key, an eight-hour authenticated lifetime, HttpOnly, SameSite=Lax and Secure in hosted mode. Dynamic pages request private, no-store caching. |
| Concurrency and privacy | Login limits and the row lock governing seat allocation live in MySQL across function instances. The Vercel-specific client IP header is used only under the platform environment. Browser errors omit connector details. Registration is open for fictional expo identities. |
| Repository history | The public remote advertised main at 4eef11b8 and no other branch or tag at inspection. All 44 paths in the reachable commit were scanned. The local .env was ignored. Current database and signing secrets and the credential signatures checked had no matches. Reviewed credential-like README values were setup placeholders. No private operational dump was identified. This audit covers reachable repository history and excludes forks and external logs. |

Keep a single stable Flask signing key for each environment. The Vercel proxy supplies the client address used by the existing shared rate limit. [Vercel request headers](https://vercel.com/docs/headers/request-headers)

## 1. Prepare the database and network

1. Choose a managed MySQL 8 service supporting InnoDB, foreign keys, enforced CHECK constraints, views, READ COMMITTED transactions and SELECT FOR UPDATE. Select a database region close to the Vercel function. Enable backups and require encrypted connections at the provider.
2. In the provider console, create an empty database such as `goinfi_expo`. Record the DNS hostname from its connection panel, TCP port, database name and username. Store passwords in your password manager. Use the certified DNS hostname even if an IP address also appears.
3. Arrange access from your administrative machine and from the Vercel function. Use provider-supported private connectivity or approved egress IPs. Standard serverless egress can change. If the provider requires fixed source addresses, confirm a compatible Vercel networking option and its pricing before selecting that combination. Avoid an unrestricted public ingress rule.
4. Create separate schema-owner and application credentials. The owner needs table and view creation and the privileges required by CREATE OR REPLACE VIEW. Keep the view owner valid after setup. The runtime account needs SELECT on the schema including the view, INSERT and UPDATE on operational tables, and DELETE on login_limits for expiry cleanup. Grant the runtime user its privileges on the prepared schema only. Provider consoles often handle database and user creation and restrict GRANT or SUPER. GoInfi's init command operates inside an existing database.
5. Set a provider-side maximum connection count for the runtime account or use the provider's transaction-compatible connection endpoint with a hard backend limit. Leave connections available for setup and recovery. The application admits four simultaneous database operations per Python process. Multiple Vercel instances can run at once. A per-process limit alone cannot enforce the database-wide budget.

## 2. Configure remote setup from Windows

From the repository root, use the project's virtual environment. In a fresh checkout create it with `py -3.13 -m venv .venv`, then run `.\.venv\Scripts\python -m pip install -r requirements.txt`.

Create a separate ignored file named `.env.expo` using the variable reference below. Keep the existing development .env for local work. Enter the setup account credentials in .env.expo. Use python-dotenv's CLI below to apply that file to individual commands. If your python-dotenv installation lacks its optional CLI dependency, the project's Flask installation already supplies Click.

| Variable | Development | Expo / production |
| --- | --- | --- |
| DB_HOST | localhost by default | Required managed DNS hostname |
| DB_PORT | 3306 by default | Provider TCP port, 1–65535 |
| DB_NAME | Local schema | Fresh expo schema |
| DB_USER | Local application user | Owner for init, restricted user for Vercel |
| DB_PASSWORD | Local user password | Corresponding provider secret |
| DB_SSL_CA | Usually empty for loopback | Optional path to the provider public CA bundle when its CA is outside the system trust store |
| SECRET_KEY | Random secret, at least 32 characters | Stable, independently generated secret shared by all workers within one environment |
| PASS_DAYS | 180 by default | Positive whole days, up to 36500 |
| CAPACITY_WARNING | 80 by default | Integer percentage from 1 through 100 |
| PRODUCTION | 0 for local HTTP | 1 for remote production setup and every hosted environment |

Generate a random SECRET_KEY with a password manager and store it directly in the secret configuration. Keep Preview and Production secrets and databases separate. Vercel supplies its system variable VERCEL automatically when system environment variables are exposed.

For a provider CA, download its **public signing certificate** from the provider's authenticated console or documented CA distribution page. Save it as `certs/provider-ca.pem` and set DB_SSL_CA to that relative path in both environments. Include that public file in your reviewed deployment commit. Keep private keys, client credentials and database dumps outside the repository. A provider using a publicly trusted CA can leave DB_SSL_CA empty. Remote hosts always use certificate-chain and hostname verification, including during setup.

## 3. Initialise once

Run from the repository root. The first command creates the tables, view and operations lock. MySQL DDL can commit statement by statement. If setup is interrupted, correct the cause and rerun init before importing records.

```powershell
.\.venv\Scripts\python -m dotenv -f .env.expo run -- .\.venv\Scripts\python setup_db.py init
```

Switch DB_USER and DB_PASSWORD in .env.expo to the restricted account. Then run the following commands. The administrator command prompts privately for a new application password.

```powershell
.\.venv\Scripts\python -m dotenv -f .env.expo run -- .\.venv\Scripts\python setup_db.py routes
.\.venv\Scripts\python -m dotenv -f .env.expo run -- .\.venv\Scripts\python setup_db.py demo
.\.venv\Scripts\python -m dotenv -f .env.expo run -- .\.venv\Scripts\python setup_db.py admin
.\.venv\Scripts\python -m dotenv -f .env.expo run -- .\.venv\Scripts\python setup_db.py gtfs
```

The routes command imports the 16 college routes. Demo configures fictional vehicles and fares. GTFS is optional and loads public reference stops. The existing `setup_db.py students` command seeds fictional applications in a development database and retains its production guard. For the public expo, register fictional students through the portal. Use each admin creation command for a distinct intended administrator. Database imports are explicit local operations. Application import, build and redeployment perform no schema initialisation or seeding.

## 4. Import the reviewed GitHub revision

1. Review your working changes, particularly the four relocated assets, then commit and push the revision you intend to release. The remote repository must contain the new files and any public CA you selected. Confirm that .env and .env.expo are ignored.
2. In Vercel choose **Add New → Project**, authorise access to the GoInfi repository and select it. Use the repository root and the **Flask** framework preset. Keep build, install and output overrides at their defaults. Vercel imports the WSGI object named app from app.py. The project selects Python 3.13 through .python-version and installs requirements.txt. [Flask deployment](https://vercel.com/docs/frameworks/backend/flask) · [Python runtime](https://vercel.com/docs/functions/runtimes/python)
3. In the project environment settings add the production column values above using the runtime database user. Mark DB_PASSWORD and SECRET_KEY sensitive. Enable system environment variables and leave Flask debugging off. Give Preview a separate disposable schema and its own administrator if you enable preview deployments. Never attach production database credentials to untrusted branch builds.
4. Select a function region compatible with the database network policy. Deploy only after the variables and allowlist are in place. Vercel terminates HTTPS. Keep platform HTTPS redirection enabled. Gunicorn and flask run are unnecessary in the Vercel build or start settings.

## 5. Check the generated HTTPS URL

1. Open /login in a private browser window. Confirm that the form has its normal styling and /static/app.css returns CSS. The public/static directory supplies these CDN URLs. Jinja templates remain inside the Python function.
2. Register a fictional student and log in. Check the session cookie in browser developer tools for Secure, HttpOnly and SameSite=Lax. Open /fleet as the student and confirm the access-denied page.
3. Select a college route and boarding point and submit an application. In a separate browser profile sign in as administrator, enter the exact fee with a fictional receipt reference, verify it and approve separately. Reopen the student's pass, then check occupancy and CSV/Excel downloads.
4. Reload in another browser session and verify the same pass and receipt. Exercise renewal, cancellation and route change using fictional records. The public deployment accepts receipt text and amount through the administrator register. It has no receipt upload directory or financial gateway.
5. Inspect build and function logs for errors, the Python version, bundle size and database timeouts. Keep credentials and student fields out of support screenshots. Use the local integration suite only against the designated development test database.

## Limits, troubleshooting and rollback

| Symptom | Check |
| --- | --- |
| Import or configuration failure | Verify the project root, Flask preset, stable SECRET_KEY, PRODUCTION=1, configuration ranges and DB_SSL_CA path. Apply environment changes with a new deployment. |
| HTTP 503 or missing records | Check database hostname, DNS, firewall, user grants, TLS chain, available connections, schema selection and the init result. Use the provider's CA and certificate hostname. Verify the provider permits the configured session isolation, time zone and query timeout settings. |
| Slow or blocked approvals | Check database region and lock contention. The global allocation lock is shared across instances. The application bounds connection establishment to 5 seconds, socket reads/writes to 20 seconds, InnoDB lock waits to 8 seconds and read-only SELECT execution to 15 seconds. Inspect the request state after a timeout before resubmitting a decision. |
| Missing CSS or scripts | Check that public/static was included in the GitHub revision. Open the individual /static URL. |
| Session lost or CSRF failure | Use HTTPS and a consistent secret across the deployment. After secret rotation, sign in again and reload old forms. |
| Bundle or export too large | Inspect the actual Vercel build output. vercel.json excludes source datasets, setup scripts, tests and separately served assets from the function. Exports are generated in memory. Keep expo reports within the platform response limit. |

The standard Python bundle limit is 500 MB uncompressed. Ordinary buffered responses have a 4.5 MB limit. Function duration depends on the plan and compute settings. Size and time large operations against the actual deployment. [Python bundle guidance](https://vercel.com/docs/functions/runtimes/python) · [Function limits](https://vercel.com/docs/functions/limitations)

To roll back, open the project's Deployments page, select the last healthy production deployment and use the available rollback or production promotion action. Verify login and one database-backed read over HTTPS. Deployment rollback changes application code and its associated configuration. The external database retains committed writes. For a database incident, restore a provider snapshot into a separate database, validate records, then switch credentials and redeploy deliberately. Retain the previous database until recovery is verified.
