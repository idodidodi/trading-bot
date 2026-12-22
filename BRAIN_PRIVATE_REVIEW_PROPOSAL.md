# Private daily review

Local implementation in the dashboard worktree. Production installation requires separate approval.

## Access

The Logs page includes a read-only **My daily review** panel inside the existing authenticated
dashboard. Use the existing Clerk identity flow in `clerk_dashboard_api.py`
and the database authorization boundary in `public.brain_my_review`. Do not
include reports in shared logs, general dashboard snapshots, exports or caches.

* Require the configured installation's `dashboard_installations.owner_id` to
  equal `auth.uid()`. Viewer and editor membership do not qualify.
* Resolve the owner through `public.telegram_recipients` for that exact
  installation and user. Match the Telegram user ID to an enabled profile
  for the installation's trusted bot. Do not accept a bot, actor or installation
  selector from the browser. Fail closed on missing, ambiguous or changed links.
  Require an explicit verified binding before exposing any earlier history.
* Return only the owner's dates and aggregate counts, with reviewed evidence
  for the selected day. Omit Telegram IDs, callback keys, chat IDs and free
  text. Limit reads to 31 days per request. No direct table access for clients.
  Set private, no-store responses and clear the panel on sign-out or account change.

## Display

Show Israel date and interval, coverage, latest successful run, and separate
counts for Good, Bad, Unscored, provisional 5, confirmed 5 and agreement. Distinguish pending,
unavailable, partial coverage and no recorded changes. Flag historical reports
before verified activation as outside coverage without modifying stored rows.

For review candidates show the signal, time, vote, score visible on the clicked
copy, and rule version. Label the report as subjective feedback. No controls
to apply rules or change scores. Use TELEGRAM_ALERT_LOGIC.md for review semantics.

## Before release

Test owner, viewer, editor, wrong installation or bot, changed recipient,
disabled profile, expired session and account switching. Verify no report data
leaks through shared APIs, logs or caching. Obtain separate approval for the
private API operation, dashboard implementation and deployment.
