# Demo checklist

Click through this by hand about an hour before the demo (and before recording the video), so a broken page
shows up then and not in front of the TAs. Every step says what you should see. It takes about 10 minutes.
Last checked on 2026-12-13: steps 6 and 10 through the API, all others by clicking in Chrome.

## Before you start

1. `docker compose up -d`, then `curl localhost:5173/api/health` → `{"postgres":"ok","mongo":"ok"}`.
2. Optional, for a clean slate: `docker compose down -v && docker compose up -d` (wipes local data; the demo
   accounts come back).
3. Open two windows: a normal one and a private/incognito one, so each has its own login.
4. All demo accounts use the password `demo1234`: `alice@`, `bob@`, `carol@`, `demo@` and the operator
   `olivia@splitmate.test`.

## Users

| # | Window | Do | You should see |
|---|---|---|---|
| 1 | A | Log in as **alice** | Home page with Friends and Groups; "Demo group" is listed |
| 2 | A | **Add group**: name "Trip", TWD, Original debts → **Create** | The new group's page; ID shown with **Copy ID** |
| 3 | B | Log in as **bob**, paste the ID under **Join with a group ID** → **Join** | Trip opens; bob is listed under Members. Repeat for **carol** if you want three people |
| 4 | A | Reload. **Add debt record**: "Dinner", 300, split equally → **Save debt record** | Dinner in Debt records; Balances: alice +200, bob −100, carol −100; History: "alice added debt record "Dinner" 300.00 TWD" |
| 5 | B | Reload. In Suggested payoffs, **Fill payoff** on "bob → alice 100" → **Save payoff** | The payoff is listed; bob's debt is gone from Balances and from the suggestions |
| 6 | A | **Delete** the Dinner record | "This expense has repayments. Delete those first." (it has bob's payoff) |
| 7 | B (as carol) | **Leave** | "You still have an unsettled balance (TWD −100.00) …": you can't leave while owing |
| 8 | A | **Switch to simplified** → confirm | The line under the title says "simplified net"; the button is gone; History shows the switch |

## Concurrency (two windows at once)

| # | Window | Do | You should see |
|---|---|---|---|
| 9 | A and B | Both logged in as **bob**, in a group where bob owes: **Fill payoff** in both, then **Save payoff** in both, as close together as you can | One saves. The other shows "debt …: already settled …, cannot apply … more". Reload it: only one payoff exists |
| 10 | `/docs` | Two windows, same expense: `PUT /api/expenses/{id}` with the same `version` in both | First 200, second 409 "Someone else changed this expense. Reload and try again." *(no edit form in the web app yet)* |

## Operator

| # | Window | Do | You should see |
|---|---|---|---|
| 11 | A | Log out; log in as **olivia** | An **Operator** link in the top bar |
| 12 | A | **Operator** page | Overview, Users, Currencies, Exchange rates, Categories |
| 13 | A | Exchange rates: USD → TWD, today, 32.5 → **Save rate** | "Saved: 1 USD = 32.5 TWD on …"; groups with USD balances now show a Net in TWD instead of "No exchange rate" |
| 14 | A | Users: **Suspend** carol | carol's status is "suspended". In carol's window, a reload sends her to the login page, and logging in says "Account is suspended" |
| 15 | A | **Reactivate** carol | carol can log in again |
| 16 | B | As **alice**, open `http://localhost:5173/admin` | You're sent back to the home page (operators only) |

## If something fails

- A step shows "Server error" or nothing loads: `docker compose logs --tail 50 backend`.
- "Not logged in" after resetting the database: log out and in again (the old token points to a deleted user).
- Net shows "No exchange rate": add a rate (step 13), or load the ECB rates (`docs/data-generation.md`).
