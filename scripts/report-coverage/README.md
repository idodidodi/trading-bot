# Linux candidate for crypto reporting

Built on scanner 4d93db5. The standalone report reader uses the existing alias tables. It does not install or replace any Brain modules. Verify the installed alias release including the separately administered Brain history reader before rollout.

Stage using ../brain-first/stage.py with this directory as --package, the exact scanner directory as --scanner, an empty directory as --brain and a new --output directory. Run test_watch.py with staged scanner files first on PYTHONPATH followed by the original scanner modules. For test_export.py create an empty UTF-8 coverage_fixture database in an isolated local PostgreSQL cluster and use the same PYTHONPATH. Set FIXTURE_SOCKET to its socket directory. Fixtures roll back.

The reporting CLI is python3 -IB crypto_reports.py --since-ms EPOCH_MS. Use a fixed rollout boundary, a trusted read-only database identity and a private output file. Replace the file atomically after a successful export. The query reconciles the earliest retained accepted receipt, including across copies. It requires access to bot_runtime, brain_numeric decisions and brain_delivery approvals. Schedule independently of scanner and execution only after approval. Monitor unclassified receipts, query time and retention. No historical entry or catch-up send is authorized.
