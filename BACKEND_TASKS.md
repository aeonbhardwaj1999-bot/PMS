# Backend tasks: bugs and unfinished features

Welcome to FMPMS. The application works end to end, but QA and the business team have logged the issues below. **All of them are backend-only.** The React frontend is finished and already calls every endpoint involved, so your fix or feature appears in the UI as soon as the backend behaves correctly. Please don't change the frontend.

## Before you start

1. Get the app running by following the [README](../README.md).
2. Use **your own database** (`docker compose up -d`, then point `DATABASE_URL` at it) so that `python -m app.seed --reset` doesn't wipe a database other people use.
3. Read these areas first: `app/models`, `app/services` (business rules), `app/api/routes` (HTTP layer) and `app/schemas` (the API contract the frontend depends on).
4. Run `pytest` and confirm it passes before you change anything.

## Ground rules

- **Do not change response shapes.** Field names and types in `app/schemas` are the contract with the frontend. If a ticket says a schema is already defined, use it as is.
- **Every ticket needs a regression test** in `backend/tests/`. For a bug, write the test that would have caught it, and watch it fail before you fix the code.
- **Schema changes need an Alembic migration** (`alembic revision --autogenerate`). Review it before committing.
- One branch and one pull request per ticket, with the ticket ID in the title (`BUG-04: …`, `F2: …`).
- `tests/test_order_flow.py::test_pending_features_return_501` lists every unfinished endpoint. When you implement one, remove its case from that test and add real tests.
- Bug tickets describe **symptoms**. Finding the root cause is part of the task, and some symptoms have causes in more than one place.

### Definition of done

- [ ] Root cause fixed (not just the symptom on one screen)
- [ ] Regression or feature tests added; `pytest` passes
- [ ] Verified in the UI with the steps from the ticket
- [ ] For bugs that corrupted stored data: a short note in the PR on how existing rows should be repaired

---

## Part A: Bugs

The steps below use the seed data (`python -m app.seed --reset`). Logins are in the README.

### BUG-01: Filtering orders by status always returns nothing
**Area:** Orders · **Severity:** Medium · **Difficulty:** ★☆☆

**Steps:** Log in as staff. On the dashboard, click the **Pending orders** tile, which reads 2. Or go to **Orders** and choose *Pending* in the status filter.

**Actual:** "No orders match these filters." Every status gives an empty list.

**Expected:** Only orders with the chosen status are listed (2 pending orders in the seed).

---

### BUG-02: Hospitals list skips records
**Area:** Hospitals · **Severity:** Medium · **Difficulty:** ★☆☆

**Steps:** Log in as staff and open **Hospitals**.

**Actual:** Page 1 shows only 2 hospitals while the footer says "Showing 1–10 of 12". Page 2 is empty. Hospitals that sort alphabetically first (Arogya Diagnostics, City Care Hospital, …) never appear.

**Expected:** Page 1 shows the first 10 hospitals alphabetically and page 2 shows the remaining 2. `page` and `page_size` behave like every other list endpoint.

---


### BUG-03: Invoice due date ignores the payment terms entered
**Area:** Billing · **Severity:** High · **Difficulty:** ★☆☆

**Steps:** As staff, open **ORD-2026-00001** (Shanti Multispeciality Hospital, default terms 15 days) and accept it. Then click **Raise invoice** → *Tax invoice* → quick terms **7 days** → create.

**Actual:** The invoice says "Within 7 days" but the due date is 15 days after the invoice date. The emailed invoice has the same contradiction. The seed already contains an invoice like this for Green Valley Medical College (15-day terms, due 30 days later).

**Expected:** `due_date = issue_date + payment_terms_days`. The hospital default applies only when no terms are given.

---

### BUG-04: Invoice GST is wrong when a line has quantity above 1
**Area:** Billing · **Severity:** High · **Difficulty:** ★★☆

**Steps:** Open order **ORD-2026-00004** (Lotus, 3 instrument sets and 5 stapler boxes) and note its total. Open its tax invoice.

**Actual:** The invoice grand total is lower than the order total. The GST column on each line looks like the tax on one unit.

**Expected:** Each invoice line has `taxable value = rate × qty` and `GST = taxable value × GST %`, rounded to paise. Invoice totals equal the order totals. Line amounts must be calculated the same way everywhere in the codebase.

---

### BUG-05: A part payment marks the invoice as fully paid
**Area:** Billing · **Severity:** High · **Difficulty:** ★★☆

**Steps:** Open the Riverside Cancer Centre tax invoice. ₹2,00,000 has been received against ₹6,88,800.

**Actual:** Status is **Paid** while the balance due is ₹4,88,800. Recording the rest of the payment fails with "Invoice is already fully paid". Because the system thinks the invoice is paid, the order could auto-complete as soon as the satisfaction letter is signed.

**Expected:** `PARTIALLY_PAID` while a balance remains, `PAID` only when the balance reaches 0. Further payments are accepted up to the balance.

---

### BUG-06: Dashboard counts paid invoices as overdue
**Area:** Dashboard · **Severity:** Medium · **Difficulty:** ★☆☆

**Steps:** As staff, look at the **Overdue invoices** tile (2). Click it, which opens Invoices → *Overdue only*.

**Actual:** The list shows 1 overdue invoice. The tile also counts the Metro Neuro Sciences invoice, which was paid in full weeks ago.

**Expected:** The dashboard count and amount match the overdue list: past due date and not `PAID` or `CANCELLED`. This applies to hospital users' dashboards too.

---

### BUG-07: Hospitals never receive tracking update emails
**Area:** Dispatch & tracking · **Severity:** Medium · **Difficulty:** ★★☆

**Steps:** As staff, add a tracking update to any dispatched shipment, or look at the seed data. Open **Email outbox** and filter by *Shipment update*.

**Actual:** "Tracking update for ORD-…" emails are addressed to our own `orders@` mailbox. Logged in as the hospital, they are missing from the hospital's outbox. The first "dispatched" email does reach the hospital correctly.

**Expected:** Every tracking update emails the hospital's address and is linked to that hospital, so it appears in the hospital's outbox.

---

### BUG-08: Cancelling an accepted order does not return stock
**Area:** Orders / Stock · **Severity:** Medium · **Difficulty:** ★★☆

**Steps:** In **Stock & products**, note the stock of *Electrosurgical Generator ESU-400*. Place an order for 2, accept it (stock drops by 2), then cancel it.

**Actual:** Stock stays reduced. The seed already shows this: the Grace Eye Institute order (ORD-2026-00008) was cancelled after acceptance, and its 2 *Ophthalmic Micro-Surgery Kits* never went back on the shelf.

**Expected:** Cancelling an `ACCEPTED` or `PROCESSING` order returns every reserved unit to stock and resets the reservations on the order lines.

---

### BUG-09: Hospital users can open other hospitals' orders 🔒
**Area:** Security / Orders · **Severity:** Critical · **Difficulty:** ★★☆

**Steps:** Log in as `portal@sunrise.example.com` and browse to `/orders/1`. That order belongs to Shanti Multispeciality Hospital.

**Actual:** The full order is shown: items, prices, shipments and invoices.

**Expected:** `404 Order not found`, the same way invoices and satisfaction reports already behave for other hospitals' records. While you are here, **audit every endpoint a `HOSPITAL` user can reach** for the same problem and list what you checked in the PR.

---

## Part B: Unfinished features

Each endpoint below already exists and returns **HTTP 501**. The frontend shows a "🚧 Coming soon · F#" notice for it. Request and response models are already in `app/schemas`. Implement the behaviour and the UI starts working with no other changes.

### F1: Order history timeline
**Difficulty:** ★☆☆ · **UI:** Order page → *Order history* card

`GET /api/orders/{id}/timeline` → `list[OrderTimelineEntry]`

- Return the order's status changes (`order_status_history`), oldest first.
- `changed_by_name` is the full name of the user who made the change, or `null` for system changes.
- Hospital users may only read their own orders (404 otherwise).

### F2: Payment reminders
**Difficulty:** ★★☆ · **UI:** Payments → *Run payment reminders now*

`POST /api/payments/reminders/run` (admin/staff) → `ReminderRunResult {checked, reminders_queued, marked_overdue}`

- Consider invoices with status `UNPAID`, `PARTIALLY_PAID` or `OVERDUE`.
- Queue a `PAYMENT_REMINDER` email to the hospital when the invoice is **due within 3 days or already overdue**. Mention the amount still due and the due date, and add the template to `services/messages.py`.
- Never remind the same invoice twice within 24 hours. Use `Invoice.last_reminder_at`.
- Move overdue `UNPAID` and `PARTIALLY_PAID` invoices to `OVERDUE`, and make sure recording a payment still works on an `OVERDUE` invoice.
- *Stretch:* run it automatically once a day. Propose an approach in the PR.

### F3: Satisfaction letter PDF
**Difficulty:** ★★☆ · **UI:** Order page / Satisfaction letters → *Download letter*

`GET /api/satisfaction-reports/{id}/letter` → `application/pdf` with `Content-Disposition: attachment; filename="<order_number>-satisfaction.pdf"`

- Content: company letterhead (`/api/dashboard/company` data), date, hospital name and address, order number, delivery date, a table of delivered items, a confirmation sentence, and boxes for signature, name, designation and hospital stamp.
- Hospital users only for their own reports.
- Choose a PDF library (e.g. `fpdf2` or `reportlab`), add it to `requirements.txt`, and explain your choice in the PR.

### F4: Upload & download the signed letter
**Difficulty:** ★★★ · **UI:** *Upload scan* button; *Signed copy* link on Satisfaction letters

`POST /api/satisfaction-reports/{id}/signed-copy` (multipart: `file`, `signed_by_name`, optional `signed_by_designation`) → `SatisfactionReportDetail`
`GET /api/satisfaction-reports/{id}/signed-copy` → the stored file

- Accept PDF, JPEG or PNG up to **5 MB**. Check the actual file contents, not just the extension or the client's content type.
- Store files under `settings.upload_path`. Never use the client's filename on disk.
- Save the path on the report and mark it signed through the existing signing logic, so order completion and the "signed" email still happen.
- Access rules: staff for any report, hospital users for their own.

### F5: Assign an engineer to a service issue
**Difficulty:** ★☆☆ · **UI:** Service issues → open an issue → *Assign engineer*

`POST /api/issues/{id}/assign` `{engineer_id, visit_date, note}` → `IssueOut`

- The user must be an active `ENGINEER`; otherwise return 400.
- The issue must not be `RESOLVED` or `CLOSED`, and the visit date must not be in the past.
- `OPEN` → `ENGINEER_ASSIGNED`. Re-assigning is allowed.
- Email the hospital the engineer's name, phone, visit date and the note.

### F6: Send emails over SMTP
**Difficulty:** ★★☆ · **UI:** Email outbox → *Send queued emails*

`POST /api/notifications/dispatch` (admin/staff) → `DispatchResult {attempted, sent, failed}`

- Send `QUEUED` notifications, plus `FAILED` ones with fewer than 3 attempts, using the `SMTP_*` settings. Test against Mailpit from `docker-compose.yml`.
- Success: `SENT` and `sent_at`. Failure: `FAILED` and `error`. Increment `attempts` either way.
- Return a clear error if SMTP isn't configured, and don't let one bad address stop the whole batch.
- *Stretch:* send automatically after each request or in the background instead of waiting for the button.

### F7: Sales report CSV
**Difficulty:** ★☆☆ · **UI:** Payments → *Sales report (CSV)*

`GET /api/reports/sales.csv?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD` (admin/staff)

- Include tax invoices (not cancelled) issued in the date range, inclusive.
- Columns: `invoice_number, issue_date, hospital, gstin, order_number, taxable_value, gst, grand_total, amount_paid, balance_due, status`.
- `text/csv`, with `filename="sales-<from>-to-<to>.csv"`. Return 422 when `date_from > date_to`.

### F8: Change password
**Difficulty:** ★☆☆ · **UI:** Click your name (top right) → *Change password*

`POST /api/auth/change-password` `{current_password, new_password}` → `{"message": "Password updated"}`

- Return 400 if the current password is wrong or the new one equals the old one.
- Store the new password as a bcrypt hash.

---

## Suggested order

| Week | Tickets |
|------|---------|
| 1: get familiar | BUG-01, BUG-02, F8, F1, BUG-06 |
| 2: money | BUG-03, BUG-04, BUG-05, F7 |
| 3: correctness & security | BUG-09, BUG-07, BUG-08, F5 |
| 4: integrations | F2, F6, F3, F4 |

Ask early if a requirement is unclear. Several of these touch money and customer communication, so confirming beats guessing.
