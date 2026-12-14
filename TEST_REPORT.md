# GoInfi verification record

## Vercel preparation · December 14, 2026

All 11 local tests passed against a fresh MySQL instance configured to require TLS. The client trusted a temporary test CA and verified the server hostname. Connecting by an address absent from the certificate failed identity verification. Six pass records survived a clean stop and restart of that instance. The temporary instance was stopped after testing.

The eight workflow tests covered both roles, manual receipt verification, rejection and approval, concurrent allocation, service requests, reports and exports. Three deployment tests checked local template and asset delivery, hosted configuration guards, remote TLS options and timeouts. A separate production-mode import rendered the login form with Secure, HttpOnly and SameSite=Lax on the session cookie. Windows HTTP smoke tests received 200 for login, CSS and JavaScript. All four relocated assets matched their committed contents after normalising line endings.

Linux x86-64 Python 3.13 dependency wheels measured 166.6 MB uncompressed. This is a dependency estimate. Actual Vercel build size, CDN routing, managed-provider connectivity and public HTTPS behaviour require the selected hosting environments. See [the deployment guide](VERCEL_DEPLOYMENT.md) for settings, repository audit scope and acceptance steps.

Executed December 11, 2026 on Windows with Python 3.13, Flask 3.1.3 and MySQL Community Server 8.0.46. Testing used a separate InnoDB instance bound to 127.0.0.1 and a dedicated goinfi_test database. Connection attempts to the existing local service without configured application credentials were denied. No operations were performed on institutional or production data.

## Functional checks

The suite in tests/test_acceptance.py contains eight integration tests, each exercising a connected scenario. All eight passed.

| Scenario | Observed result |
| --- | --- |
| Authentication and validation | Student registration and both roles' login succeeded. Duplicate email and roll, student access to fleet management, invalid route-stop selection, malformed email and missing CSRF were rejected. |
| Import accuracy | The database contained the 16 supplied routes and the JSON's ordered boarding names and times. Running setup again preserved existing records. |
| Student and administrator journey | Submission, duplicate prevention, payment gate, approval and pass rendering worked. Expiry released a seat. Renewal reallocated it, transfer applied the fee difference and cancellation released the destination seat. A conflicting request was blocked. |
| Full destination | Transfer approval failed on a full bus. The original route and verified payment remained in the database. Another student's pass was absent from the viewer's pass list and an attempted cancellation was rejected. |
| Concurrent final seat | Two independent database connections attempted approval on a one-seat route. One approval committed, one received a capacity error and occupancy was exactly one. |
| Exports | All seven report queries returned CSV and Excel downloads. Each workbook opened successfully with openpyxl. |
| Fleet edits and review | A mismatched payment was rejected. Rejection closed the request and repeated approval failed. A boarding-point edit appeared on its route page. An occupied bus could not be deactivated. Payment and passenger searches returned matching records. |
| Withdrawal and profile | Withdrawal updated the request state. An email update retained the student role despite an injected role field. Invalid Unicode CSRF and a SQL-like search term were handled. |

The tests append synthetic records only to the named test database. Run `python -m unittest discover -s tests -v` with the dedicated database credentials. The README lists the environment setup.

## Persistence and source data

The isolated MySQL server was shut down cleanly and started again. The pass count and highest pass ID were both 22 before and after restart. Subsequent application requests and integration tests reopened the database successfully.

The primary schedule was extracted from its four side-by-side table columns. A rendered page inspection and a second extraction based on the time cells' PDF coordinates checked the results. The independent script matched all 174 boarding names and times in sequence and each listed college arrival at 08:40. The per-route counts in order are 12, 9, 15, 8, 8, 13, 11, 15, 16, 12, 23, 9, 6, 6, 8 and 3. To repeat the independent check, install PyMuPDF in a development environment and run `python scripts/verify_schedule.py`.

The GTFS audit found one agency, one calendar record, 1,031 routes, 44,892 trips, 1,132,807 stop times and 5,028 stops. The feed metadata lacked its contact email and contact URL. No exact duplicate rows or missing parent keys appeared in the five tested agency, route, service, trip and stop relationships. All 5,028 reference stops were imported into MySQL.

## Browser and visual checks

Headless Chrome rendered login, dashboard, route directory, route details and application controls, digital pass, administrator overview, request review, payment review and reports. Desktop and mobile checks used 1280×820 and 390×820 viewports. Screenshot inspection covered the document layout, forms, navigation and tables. Measured document widths stayed within both viewport widths. The occupancy chart rendered with its accompanying report table.

A separate live Chrome session registered a student, used the password visibility control, logged in, submitted a boarding point, switched to the administrator, recorded a receipt, approved the application, switched back and displayed the active digital pass. The mobile navigation expanded correctly. The review led to an eligibility message on route details for students who already have a pass, and a displayed fee difference for transfers.

## Limits

These results cover the local MySQL and Chrome configurations above. Public HTTPS deployment, host recovery from a backup, physical printing, Safari, Firefox, screen readers and institutional identity verification were outside the executed checks. The report suite opens exported workbooks and exercises the allocation rules; it does not independently reconcile every report cell against an external accounting system. The capacity race exercises two simultaneous reviewers and does not establish a large-fleet throughput benchmark.
