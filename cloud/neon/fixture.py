"""Prepare only an empty, private test cluster. Never reads application DSNs."""
import ast
import os
from pathlib import Path
import psycopg

if os.getenv('PGDATABASE')!='trading_bot_test' or not os.getenv('PGHOST','').startswith('/'):
    raise SystemExit('Requires Unix socket and disposable trading_bot_test')
root=Path(__file__).resolve().parents[2]
module=ast.parse((root/'scripts/setup-postgres-tests.py').read_text())
files,=[ast.literal_eval(node.value) for node in module.body if isinstance(node,ast.Assign)
        and getattr(node.targets[0],'id',None)=='files']
with psycopg.connect('',autocommit=True) as db:
    if db.execute("SELECT to_regnamespace('auth')").fetchone()[0]:
        raise SystemExit('Expected a new fixture')
    for name in files+['kraken-futures.sql','telegram-group-sound.sql','local-clerk-api.sql']:
        db.execute((root/'cloud'/name).read_text(),prepare=False)
    db.execute(Path(__file__).with_name('display.sql').read_text(),prepare=False)
