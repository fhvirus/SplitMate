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

## 3. Friends and groups

The home page has two lists:

- **Friends** — a group of exactly two people. **Add friend**, type a name and the standard currency, then **Create**. Share the **group ID** on that page so the other person can join.
- **Groups** — three or more people. **Add group** also asks for the settlement mode:
  - **Original debts:** every expense creates debts ("Bob owes Alice 100"), and a payoff settles those debts.
  - **Simplified net:** the system only keeps each person's net balance per currency.
    A group can switch from original to simplified later with **Switch to simplified** on its page, but never back.

A group of exactly two people is listed under Friends. Until the second person joins, a friend you just added stays under Friends on this browser.

**Join:** paste a group ID under **Join with a group ID** and click **Join**. No approval is needed.

**Leave:** on the page, click **Leave**. You can only leave when you're settled up: you owe nothing and nobody owes you, in every currency. Your past records stay, but you can't be added to new ones. You can re-join later with the group ID.

## 4. Debt records, payoffs and balances

Open a friend or a group.

The buttons **Add debt record** and **Add payoff record** are at the top. Below them, the page has two columns:

| Section | What it shows |
|---|---|
| Payoff records (left) | **Suggested payoffs** (who should pay whom, per currency, with **Fill payoff**), then each repayment: amount, currency, the creditor who received it and the debtor who paid |
| Debt records (left) | Each expense: amount, currency, creditors (who paid) and debtors (who owes). Several people can be on either side |
| Members (right) | Current members, and who has left |
| Balances (right) | The group's **standard currency**, and each person's **asset** (the group owes them) and **debt** (they owe), per currency, plus a net in the standard currency. The net uses the newest stored exchange rate; "No exchange rate" means none is stored yet (an operator can add one) |
| History (right) | Who changed what and when: records added, edited or deleted, members joining or leaving, the mode switch |

**Add debt record:** a description, date, currency, amount and optional category and note. Split it **equally**, by **exact amounts**, or **by ratio** across the debtors you check. One creditor can pay the whole amount, or several creditors can each enter what they paid.

**Add payoff record** records one person paying another back, in the same currency as the debt. In original-debts mode it is applied to the oldest open debts first. **Fill payoff** on a suggestion fills the form for you.

**Delete** removes a record from the totals but keeps it in the list (shown as deleted). A debt record that already has payoffs can't be deleted: delete its payoffs first.

*(not yet)* Editing a record, exchanges between two currencies, moving a debt to another group, and a "my records" page across all groups: these work in the API only. See [Try the API in the browser](#try-the-api-in-the-browser).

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
With the demo data on (the default), log in as **`olivia@splitmate.test` / `demo1234`**.
There is no sign-up for operators. To make another account an operator, promote it from a terminal in the repo folder:

```bash
docker compose exec postgres psql -U splitmate -d splitmate \
  -c "UPDATE users SET role='operator' WHERE email='you@example.com'"
```

Log out and log in again to see the **Operator** link. The operator page has:
- **Overview:** users by status, groups by mode, expenses per currency, top categories.
- **Users:** search by name or email; suspend or reactivate (a suspended user is logged out and can't log in).
- **Currencies:** add one (0–2 decimals), deactivate or activate. A deactivated currency stays on old records.
- **Exchange rates:** add a rate, or correct the one for the same pair and day.
- **Categories:** add one.

## 6. Something's wrong?

| Problem | Fix |
|---|---|
| Page doesn't load | Is Docker Desktop running? Run `docker compose ps`: all four services should be "running". |
| "Wrong email or password" | Check the email; passwords are case-sensitive. There is no password reset yet. To start over, wipe everything: `docker compose down -v && docker compose up -d` (deletes **all** accounts and data). |
| "Account is suspended" | An operator suspended the account. |
| Anything else | `docker compose logs backend` shows the server's errors. More setup help is in the README, section "Setup details". |
