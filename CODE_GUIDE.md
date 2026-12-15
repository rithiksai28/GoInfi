# Presenting GoInfi

## Follow one application

Start with the form in templates/detail.html. The route ID, selected boarding point and CSRF token travel in a POST to /requests. Flask identifies the current user from the signed session and reloads their role from MySQL. The student ID comes from that authenticated record. Changing a form field cannot select another student.

The requests_page handler opens a transaction and calls workflow.submit. That function checks the student's pending requests, current pass and the selected route-stop pair. It copies the quoted fee into requests. On success the handler redirects to a GET so refreshing the page retrieves the saved result.

The student submits a fictional reference at /requests/<id>/payment. An administrator reviews the stored submission at /review/<id>/verify. workflow.decide compares Decimal amounts exactly and writes the verifier and timestamp to payments. A separate approval POST allocates the seat and creates a pass. These are deliberately separate database commits. A failure to allocate leaves the verified receipt available for the next review.

## Read the code in this order

| File | What to explain |
| --- | --- |
| schema.sql | Identity, vehicles, routes, per-route stops, requests, verified receipts, passes and audit history. |
| database.py | Connection scope, dictionary cursors, isolation, commit, rollback and closing resources. |
| workflow.py | Submission eligibility, fee calculation, payment recording, final-seat checks and service decisions. |
| app.py | HTTP entry points, authentication, input checks, restricted views, configuration edits and exports. |
| reports.py | Readable SELECT statements shared by reports and role-specific screens. |
| templates and static | Jinja renders HTML. CSS controls layout and print presentation. JavaScript handles menus, confirmation, password visibility, filtering and printing. |
| setup_db.py | Repeatable schema setup, structured route import, public stop import and fictional operations. |
| tests/test_acceptance.py | Flask test clients, real database transactions and competing approval threads. |

## Database relationships

A route references a bus. A unique bus_id prevents assigning one bus to two routes. Boarding points carry a route and a sequence. The composite foreign key (route_id,point_id) on requests and passes enforces route membership even if an invalid form bypasses browser validation. Requests contain the requested destination, original route for changes and a pass ID where applicable. Payment request_id is both its primary key and a foreign key. This permits one verification for each charge.

The fleet view counts current passes when reading a route. The date filter automatically removes expired allocations. Editing a bus changes its configured capacity. Approval changes the allocation by inserting or updating a pass. These operations use the same lock. The design preserves references through deactivation and cancellation.

## Transaction walkthrough

Each capacity-changing operation obtains the singleton operations_lock row with SELECT FOR UPDATE before reading availability. With READ COMMITTED, the next writer sees the previous committed allocation after obtaining the lock. Two administrators can read reports concurrently. Two approvals queue briefly. The first can claim the last seat and the second receives a capacity error. This simple fleet-wide lock trades write throughput for an allocation protocol students can explain and audit. All writers must use it.

A route change updates the route and boarding point together on the original pass. A failed destination check raises a validation error before that update. database.transaction rolls back the entire decision. Renewal uses the later of expiry and yesterday as the extension base; adding the configured number of days makes today the first valid day when reactivating.

## Authentication and HTML

Registration always creates the Student role. Werkzeug hashes the password with a salt. Login compares the submitted password using check_password_hash. A successful login clears the old session and issues a new CSRF token. Cookies carry a signed session identifier payload, so keep confidential data out of the session. The secret key protects integrity. Every protected request retrieves the user's current database role. POSTs compare a random session token against the hidden form field. Login limits are persisted in MySQL per client address.

Jinja escapes text inserted into templates. Queries bind values as parameters. Dynamic report choices and filter column names come from server-side allowlists. SQL constraints supply a second validation layer. Configuration and credentials come from process environment variables or the ignored local .env file.

## Data science and presentation

scripts/audit_gtfs.py uses Pandas to inspect completeness, exact duplicates and foreign references across the feed. The application imports only the supplementary stop catalogue. reports.py computes allocations and demand from operational tables. The reports handler constructs a Pandas DataFrame and writes CSV or an Excel workbook. The occupancy chart stacks reserved and available seats using the same query as the table.

## Expo questions

**What happens if the server restarts?** MySQL persists applications, receipts and passes. A stable Flask secret preserves the integrity of existing sessions across worker restarts.

**Why can a verified applicant still be waiting?** A receipt establishes payment. Approval also requires an eligible student, operational destination and available seat.

**What happens when a student changes their profile?** They can update their contact email. Identity fields stay read-only in the student portal.

**How can a public bus stop help with setup?** The administrator can look up a name and reference coordinate. A public route or approximate match does not establish a college boarding location.

**How would you run this beyond the expo?** Use HTTPS, Gunicorn, a persistent private MySQL service, restricted credentials, identity verification and tested database backups. The Windows development commands and Linux startup command are in README.md.
