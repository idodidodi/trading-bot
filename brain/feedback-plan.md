# Personal feedback and rule review

The first implementation covers voting and weekly reports. Personal rule changes remain a proposal. Keep the shared scanner, original signals, Telegram delivery
and other users' ratings unchanged. Personal ranking is opt-in and can be
turned off without losing feedback.

## 1. Capture what the user actually saw

Show machine stars and the reason alongside Good / Bad buttons in the
personal signal view. Ask “Would you choose this setup?” Allow a user to
clear or change their vote. Unrated means no opinion. Keep an optional
note. A vote describes preference, independent of subsequent profit or loss.

Save an immutable snapshot at display time in PostgreSQL with the authenticated
user ID, signal ID, display time, machine stars, rule version, evidence
(strategy, side, timeframe, source, parent and momentum), and any personal
adjustment shown. Link votes to that snapshot. Keep edit timestamps and
count only the latest active vote per user and signal. Enforce ownership
server-side using Clerk identity. Never reconstruct the displayed score
from the live ratings view, which can change after invalidation.

## 2. Review agreement weekly

Start with a read-only weekly agent review per user. Compare the past week
with the trailing four weeks, separating rule versions. Report unique
signals shown, rated and skipped, plus Good and Bad counts and rates by
machine star level. Show whether Good rates rise with stars and quantify
the association with rank correlation when both variables vary. Flag
small samples, uneven voting coverage and votes entered long after display.
Separate subsequently invalidated signals. Keep personal scores out of
the machine agreement calculation.

Show examples of both high-rated signals marked Bad and low-rated signals
marked Good. Compare like setups by strategy, timeframe, direction and
momentum. For example, check whether the same user repeatedly likes
countertrend pins despite the deduction. With sparse or inconsistent
evidence, report uncertainty and collect more votes.

## 3. Ask before changing personal rules

For a repeated mismatch, the agent proposes a specific matching condition,
sample counts, example signals and the effect of a simulated +1 or -1
on prior ratings. Ask the user to approve, revise or decline. No response
leaves rules unchanged. A single vote never changes future ratings.

Future work after explicit approval would apply a versioned rule to future matches for that
user only. Start with a total adjustment capped at one star either way,
bounded to 1–5. Show machine and personal stars separately with reasons.
Record approval, effective time and rollback history. Compare agreement
on fresh votes in later reviews. Ask again before revising the rule.

## Release checks

Verify cross-user isolation, vote edits and deletion, late invalidation,
empty and single-class reports, repeated review runs, approval enforcement,
score limits and rollback. Confirm identical original signal IDs, alert
delivery and machine scores with personal ranking enabled or disabled.
