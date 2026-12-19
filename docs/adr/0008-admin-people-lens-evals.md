# ADR 0008: Managing people, comparing roles, showing the measurements

## Context

Until now the only accounts were five demo users written in code. An administrator needs to
add real employees, remove access, clear old audit history, check what each role would be
given, and see how well the system performs.

## Decisions

**People are managed in the app, documents stay in the repository.** An administrator can
add a person, change their role and department, deactivate or reactivate them, and reset a
password. Document access is not edited in the app: documents are files with front matter,
so a change is reviewed in git and re-indexed. A second place to edit access would also be a
second place to get it wrong.

**Passwords.** The server makes a random temporary password, shows it to the administrator
once, and stores only the Argon2 hash. It never appears in the audit log. A person with a
temporary password can do nothing except choose a new one: the server answers every other
route with 403, so this is not only a screen the browser hides. New passwords need 12
characters, must not contain the username, and must not be a common one. Any change to an
account ends that person's other sessions (the token version goes up).
An administrator cannot change, deactivate or reset their own account, so the one person
asking cannot lock everyone out. Another administrator does it.

**Audit history can be cleared, and clearing leaves a note.** The administrator picks older
than 90, 30 or 7 days, or everything. Afterwards one entry stays: who cleared, when, how many
were removed and which scope. If history could vanish with no trace, the log would not mean
much. The administrator was told this and can ask for the alternative.

**The daily question limit has its own counter.** It used to be counted from the audit log,
so clearing the log would have given everyone a fresh allowance. Counts now live in a small
`usage_daily` table, one row per person per day.

**Role lens.** One question asked as two to four people. By default it only searches, which
uses no AI requests; an explicit option also asks the model for each person's answer, and
those count against the daily limit. It uses the real search and the real access filter, so
what it shows is what those people would be given.

**Evaluations.** The screen reads the saved result files from `evals/results` and draws them.
A button re-runs the search check against the live index (no AI requests). The answer and
attack evaluations call the model, so they stay as commands.

## Consequences

- The database gained `must_change_password`, `usage_daily` and an audit `detail` column.
  The app adds each at start-up with `IF NOT EXISTS`, so an older database upgrades itself.
- Account changes are audited, with the reason in words.
- The charts follow the same rules everywhere: one baseline, a number at each bar tip, a
  legend when there are two series, a table version, and colours that stay distinguishable
  for colour-blind readers (checked with a script).
