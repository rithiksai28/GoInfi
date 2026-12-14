# GoInfi interface

The workspace uses a navy navigation rail, a light neutral working surface and deep green primary actions. The GoInfi route mark appears beside the wordmark. Blue links identify navigation. Operational state is always written in text.

## Composition

The desktop shell has a 232px navigation column, a compact context header and a content column capped at 1200px. At 760px the shell becomes a single column and the navigation collapses behind a labelled menu. Search and configuration forms wrap onto their own lines. Wide data tables scroll inside their containers.

System sans-serif type keeps the application independent of remote fonts. Page headings range from 26 to 34px. Section headings use 21px. Table data uses 14px and auxiliary fields use 13px. Related controls share baseline alignment and 6px corner radii. Dividers group data without elevating individual metrics into cards.

## Reusable patterns

- A full-width ledger for actionable review queues.
- Route tables for comparing fees, times and availability.
- An ordered sequence for boarding-point details.
- Expandable request records for payment or allocation decisions.
- Labelled form controls with visible keyboard focus and native validation.
- One compact document per pass. Print styles isolate the selected pass.
- A stacked horizontal occupancy chart backed by the report's accessible data table.

Use the CSS tokens in public/static/app.css for changes to shared colour and spacing. Keep account access, errors, empty states and concrete next actions visible. The sign-in form and registration form use the same narrow column and wordmark as each other.
