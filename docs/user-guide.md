# SplitMate: getting started

A short guide for someone opening SplitMate for the first time.
It describes the system **as it works today**; parts that are still being built are marked *(not yet)*.

## 1. Start the system

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) running. In the repo folder:

```bash
docker compose up -d
```

Wait about a minute the first time. Then open **http://localhost:5173** in your browser.

To stop: `docker compose down`. Your data is kept until you run `docker compose down -v`.

## 2. Create an account and log in

**Quickest way:** log in with a demo account. All four are members of "Demo group":

| Email | Password |
|---|---|
| `demo@splitmate.test` | `demo1234` |
| `alice@splitmate.test` | `demo1234` |
| `bob@splitmate.test` | `demo1234` |
| `carol@splitmate.test` | `demo1234` |

It is created automatically while demo data is on (the default for this test setup). It can be turned off or changed in `.env`; see the README, section "Setup details".

**Your own account:**

1. On the login page, click **Register**.
2. Enter a name, an email and a password (at least 8 characters), and click **Create account**.
   You are logged in right away.
3. Next time, use **Log in** with the same email and password.
4. **Log out** is at the top right.

The email is only used as your login name; nothing is sent to it.

To try the system as two people (for example, two friends splitting a bill), register two accounts
and use two browser windows, one of them private/incognito, so each window has its own login.

## 3. Groups

On **My groups**:

1. Under **New group**, type a name (e.g. "Tokyo trip").
2. Pick the **base currency** (used later to show totals) and the **settlement mode**:
   - **原始債權 (original debts):** every expense creates debts ("Bob owes Alice 100"), and repayments settle specific debts.
   - **簡化淨額 (simplified net):** the system only keeps each person's net balance per currency and suggests the fewest payments.
     A group can switch from original to simplified later, but never back.
3. Click **Create**. You are the first member.

Click a group to open it. The page shows its members and its **Group ID**.

**Join a group:** ask a member for the Group ID, paste it under **Join a group** on My groups, and click **Join**. No approval is needed.

**Leave a group:** on the group's page, click **Leave group**. You can only leave when you're settled up: you owe nothing and nobody owes you, in every currency. Your past records stay in the group, but you can't be added to new ones. You can re-join later with the Group ID.

## 4. Expenses, repayments, balances *(API only for now)*

The group page has placeholders for these sections. Expenses, repayments, balances, the debt list and
suggested repayments already work in the API (see [Try the API in the browser](#try-the-api-in-the-browser));
the web pages are being built:

| Section | What it will do |
|---|---|
| Expenses | Record who paid and how the cost is split (equally, by ratio, or exact amounts) |
| Repayments | Record that someone paid someone back |
| Balances | Show what each member is owed or owes, per currency |
| Suggested repayments | Show who should pay whom to settle up |
| History | Show who changed what, and when |

### Try the API in the browser

The API page at **http://localhost:5173/docs** lets you call every endpoint, but you must give it a login token first:

1. Open **`POST /api/auth/login`** → **Try it out**, body `{"email": "demo@splitmate.test", "password": "demo1234"}` → **Execute**.
   Copy the `access_token` value from the response (without the quotes).
2. Click **Authorize** (padlock, top right), paste the token into **Value** (without the word `Bearer`) → **Authorize** → **Close**.
3. Now every **Try it out** is sent as that user. For example: `GET /api/groups` (the Demo group's id),
   `GET /api/groups/{group_id}/members` (user ids), then `POST /api/groups/{group_id}/expenses`:
   ```json
   {"title": "Dinner", "expense_date": "2026-12-08", "currency": "TWD", "amount": "900",
    "split_method": "equal",
    "payers": [{"user_id": 1, "paid_amount": "900"}],
    "splits": [{"user_id": 1}, {"user_id": 2}, {"user_id": 3}]}
   ```
   (use the user ids from the members list).

- **Another user:** Authorize → **Logout**, then log in as e.g. `alice@splitmate.test` / `demo1234` and paste her token.
- The token lasts 12 hours, but reloading the page forgets it: paste it again.
- **"Not logged in" / "Account not active" after resetting the database:** your token points to a user that no longer exists. Log in again.

## 5. Operator account (業務經營者)

Operators are SplitMate staff. They see an extra **Operator** link at the top.
There is no sign-up for operators: register a normal account, then promote it from a terminal in the repo folder:

```bash
docker compose exec postgres psql -U splitmate -d splitmate \
  -c "UPDATE users SET role='operator' WHERE email='you@example.com'"
```

Log out and log in again to see the **Operator** link. *(not yet)* The operator pages for currencies, rates, categories, users and reports.

## 6. Something's wrong?

| Problem | Fix |
|---|---|
| Page doesn't load | Is Docker Desktop running? Run `docker compose ps`: all four services should be "running". |
| "Wrong email or password" | Check the email; passwords are case-sensitive. There is no password reset yet. To start over, wipe everything: `docker compose down -v && docker compose up -d` (deletes **all** accounts and data). |
| "Account is suspended" | An operator suspended the account. |
| Anything else | `docker compose logs backend` shows the server's errors. More setup help is in the README, section "Setup details". |
