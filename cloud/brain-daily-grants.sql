BEGIN;
GRANT USAGE ON SCHEMA brain_cards TO brain_daily_reviewer;
GRANT SELECT ON brain_cards.reviewers,brain_cards.vote_changes TO brain_daily_reviewer;
GRANT INSERT ON brain_cards.daily TO brain_daily_reviewer;
COMMIT;
