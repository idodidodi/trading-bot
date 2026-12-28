-- Run once as the bot_runtime owner before installing writers. Never reset the sequence.
BEGIN;
CREATE TABLE bot_runtime.signal_aliases (
  canonical text PRIMARY KEY,
  serial_no bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
  prefix text NOT NULL CHECK(prefix ~ '^[CSFO]-[A-Z0-9]+$'),
  parents text[] NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE bot_runtime.signal_alias_keys (
  reference text PRIMARY KEY,
  canonical text NOT NULL REFERENCES bot_runtime.signal_aliases
);
CREATE INDEX signal_alias_reverse ON bot_runtime.signal_alias_keys(canonical);
CREATE VIEW bot_runtime.signal_alias_lookup AS
 SELECT k.reference, a.prefix||'-'||lpad(a.serial_no::text,greatest(6,length(a.serial_no::text)),'0') AS alias,
  ARRAY(SELECT p.prefix||'-'||lpad(p.serial_no::text,greatest(6,length(p.serial_no::text)),'0')
        FROM unnest(a.parents) WITH ORDINALITY AS ref(key,ord)
        JOIN bot_runtime.signal_alias_keys pk ON pk.reference=ref.key
        JOIN bot_runtime.signal_aliases p ON p.canonical=pk.canonical ORDER BY ord) AS parents
 FROM bot_runtime.signal_alias_keys k JOIN bot_runtime.signal_aliases a USING(canonical);
REVOKE ALL ON bot_runtime.signal_aliases,bot_runtime.signal_alias_keys,bot_runtime.signal_alias_lookup FROM PUBLIC;
GRANT SELECT,INSERT ON bot_runtime.signal_aliases,bot_runtime.signal_alias_keys TO trading_worker;
GRANT SELECT ON bot_runtime.signal_alias_lookup TO trading_worker;
COMMIT;
