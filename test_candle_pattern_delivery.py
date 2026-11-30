"""Asset-type Pin-Bars destinations for candle patterns; no external sends, disposable PG only."""
import json
import contextlib
import io
import os
import re
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from psycopg.types.json import Jsonb

import telegram_routing as routing
from platform_app import TelegramDestinationError
from test_postgres_support import PostgresTestCase, TestStore


class RouteValidationTests(unittest.TestCase):
    def test_route_is_optional_and_never_inferred_from_other_groups(self):
        value = routing.validate({'general': '-111', 'other-signals': '-222'})
        self.assertNotIn('candle-patterns', value)
        for market in ('forex', 'crypto', 'stocks', 'other'):
            self.assertEqual(value[market + '.pin-bars'], '')
            self.assertEqual(routing.validate({market + '.pin-bars': '-333'})[market + '.pin-bars'], '-333')
        with self.assertRaises(ValueError):
            routing.validate({'candle-patterns': 'not a chat'})

    def test_event_identity_survives_missing_route_metadata(self):
        self.assertTrue(routing.candle_pattern_event('notification:candle-patterns:abc'))
        self.assertTrue(routing.candle_pattern_event('x', notification_key='candle-patterns:abc'))
        self.assertTrue(routing.candle_pattern_event('x', payload={'strategy': 'candle-patterns'}))
        self.assertFalse(routing.candle_pattern_event('notification:pin-bars:abc'))


class MarketPinBarDeliveryTests(PostgresTestCase):
    def setUp(self):
        self.store = TestStore()
        self.key = 'candle-patterns:test'
        self.event = 'notification:' + self.key
        asset = dict(id='TEST', provider='csv', enabled=True, timeframes=['1h'], scan_strategies=['candle-patterns'])
        signal = dict(strategy='candle-patterns', stage='confirmed', symbol='TEST',
                      source='csv:configured:TEST', timeframe='1h', selection_revision=1)
        with self.store.connect() as db:
            db.execute('INSERT INTO managed_config VALUES(1,1,0,%s)', (json.dumps(dict(assets=[asset])),))
            db.execute('INSERT INTO candle_pattern_signals VALUES(%s,%s,%s)', ('test', 1000, json.dumps(signal)))

    def routes(self, candle=''):
        with self.store.connect() as db:
            db.execute('''INSERT INTO public.telegram_routes VALUES(
                '00000000-0000-0000-0000-000000000002',1,%s)
                ON CONFLICT(installation) DO UPDATE SET routes=excluded.routes,
                revision=public.telegram_routes.revision+1''',
                (Jsonb({'general': '-111', 'other-signals': '-222',
                        'forex.pin-bars': '-444', 'stocks.pin-bars': '-777',
                        'other.pin-bars': '-888', 'crypto.pin-bars': candle}),))

    def remember(self):
        with self.store.connect() as db:
            return routing.remember_candle_pattern(db, self.event, 'crypto')

    def deliver(self, send=None):
        return routing.deliver_routed(self.store, '123:test', '-555',
            'Pattern: Hammer', self.event, send or Mock(), notification_key=self.key)

    def test_unconfigured_route_stores_no_delivery_or_future_backlog(self):
        self.routes()
        self.assertFalse(self.remember())
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM telegram_event_routes').fetchone()[0], 0)
        with self.assertRaises(routing.CandlePatternRouteUnavailable):
            routing.select(self.store, self.event, '-555', notification_key=self.key)
        # Configuring a group does not make a previously unqueued event eligible.
        self.routes('-333')
        with self.assertRaises(routing.CandlePatternRouteUnavailable):
            routing.select(self.store, self.event, '-555', notification_key=self.key)

    def test_only_asset_type_group_even_when_other_destinations_are_available(self):
        self.routes('-333')
        self.assertTrue(self.remember())
        self.assertEqual(routing.select(self.store, self.event, '-555'), ('-333', ''))
        with patch('telegram_portfolio.deliver_portfolio') as portfolio, \
             patch('telegram_personal.deliver_personal') as personal, \
             patch('telegram_delivery.deliver', return_value='sent') as delivery:
            self.assertEqual(self.deliver(), 'sent')
            self.assertEqual(delivery.call_args.args[2], '-333')
            portfolio.assert_not_called()
            personal.assert_not_called()

    def test_destination_error_never_uses_general_or_personal_fallback(self):
        self.routes('-333')
        self.remember()
        with patch('telegram_portfolio.deliver_portfolio') as portfolio, \
             patch('telegram_personal.deliver_personal') as personal, \
             patch('telegram_delivery.deliver', side_effect=TelegramDestinationError('unavailable')) as delivery:
            with self.assertRaises(TelegramDestinationError):
                self.deliver()
            self.assertEqual(delivery.call_count, 1)
            self.assertEqual(delivery.call_args.args[2], '-333')
            portfolio.assert_not_called()
            personal.assert_not_called()

    def test_near_payload_never_reaches_existing_subscriptions_or_chasing(self):
        self.routes('-333')
        self.remember()
        with patch('telegram_portfolio.deliver_portfolio') as portfolio, \
             patch('telegram_personal.deliver_personal') as personal, \
             patch('telegram_asset_subscriptions.deliver_subscriptions') as subscriptions, \
             patch('near_alerts.allows_destination') as near_policy, \
             patch('chasing_runtime.enroll_automatic') as chasing, \
             patch('telegram_delivery.deliver', return_value='sent') as delivery:
            result = routing.deliver_routed(self.store, '123:test', '-555', 'Pattern: Hammer',
                self.event, Mock(), notification_key=self.key,
                payload=dict(asset='NEARUSD', timeframe='4h', strategy='candle-patterns'))
            self.assertEqual(result, 'sent')
            self.assertEqual(delivery.call_args.args[2], '-333')
            portfolio.assert_not_called()
            personal.assert_not_called()
            subscriptions.assert_not_called()
            near_policy.assert_not_called()
            chasing.assert_not_called()

    def test_unset_or_changed_route_retires_stale_queued_event(self):
        self.routes('-333')
        self.remember()
        for current in ('', '-666'):
            self.routes(current)
            with patch('telegram_delivery.deliver') as delivery, \
                 patch('telegram_portfolio.deliver_portfolio') as portfolio, \
                 patch('telegram_personal.deliver_personal') as personal:
                self.assertEqual(self.deliver(), 'suppressed')
                delivery.assert_not_called()
                portfolio.assert_not_called()
                personal.assert_not_called()

    def test_old_shared_cache_or_missing_metadata_cannot_leak(self):
        self.routes('-333')
        with self.store.connect() as db:
            db.execute("INSERT INTO telegram_event_routes VALUES(%s,'crypto','rsi','-111','-111')", (self.event,))
        with patch('telegram_delivery.deliver') as delivery, \
             patch('telegram_portfolio.deliver_portfolio') as portfolio, \
             patch('telegram_personal.deliver_personal') as personal:
            self.assertEqual(self.deliver(), 'suppressed')
            with self.store.connect() as db:
                db.execute('DELETE FROM telegram_event_routes WHERE event=%s', (self.event,))
            self.assertEqual(self.deliver(), 'suppressed')
            delivery.assert_not_called()
            portfolio.assert_not_called()
            personal.assert_not_called()

    def test_current_asset_eligibility_rechecked_before_send(self):
        self.routes('-333')
        self.remember()
        with patch('candle_pattern_runtime.delivery_eligible', return_value=False) as eligible, \
             patch('telegram_delivery.deliver') as delivery:
            self.assertEqual(self.deliver(), 'suppressed')
            self.assertEqual(eligible.call_args.args[1], self.key)
            delivery.assert_not_called()

    def test_durable_destination_deduplication_on_retry(self):
        self.routes('-333')
        self.remember()
        send = Mock(return_value=123)
        identity = dict(sender_id='00000000-0000-0000-0000-000000000003', device='test', environment='test')
        with patch('telegram_delivery.source', return_value=identity):
            self.assertEqual(self.deliver(send), 'sent')
            self.assertEqual(self.deliver(send), 'suppressed')
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.args[1], '-333')

    def test_migration_rerun_preserves_asset_selections_and_owner_routing(self):
        config = dict(assets=[dict(id='TEST',enabled=True,scan_strategies=['rsi'])])
        with self.store.connect() as db:
            db.execute('UPDATE managed_config SET revision=7,payload=%s WHERE id=1', (json.dumps(config),))
            db.execute('DELETE FROM candle_pattern_signals')
            migration = Path('cloud/candle-patterns.sql').read_text()
            db.execute(migration, prepare=False)
            db.execute(migration, prepare=False)
            row = db.execute('SELECT revision,payload FROM managed_config').fetchone()
            self.assertEqual(row[0], 7)
            self.assertEqual(json.loads(row[1]), config)
            db.execute("SELECT public.dashboard_validate_scan_strategies('{\"scan_strategies\":[\"candle-patterns\"]}')")
            self.assertFalse(db.execute("SELECT 'candle-patterns'=ANY(public.telegram_route_keys())").fetchone()[0])
            db.execute('SET LOCAL ROLE authenticated')
            db.execute("SELECT set_config('test.auth_uid','00000000-0000-0000-0000-000000000001',true)")
            result = db.execute("SELECT public.dashboard_api('00000000-0000-0000-0000-000000000002','/api/candle-patterns')").fetchone()[0]
            self.assertEqual(result['strategy'], 'candle-patterns')
            self.assertEqual(result['signals'], [])
            result = db.execute("SELECT public.dashboard_api('00000000-0000-0000-0000-000000000002','/api/telegram-routing',%s)",
                (Jsonb(dict(action='save',revision=0,routes={'stocks.pin-bars': '-333'})),)).fetchone()[0]
            self.assertEqual(result['routes']['stocks.pin-bars'], '-333')

    def test_cli_has_no_new_candle_pattern_route(self):
        import telegram_setup
        self.routes()
        with patch('telegram_setup.load_env'), \
             patch('telegram_setup.send_telegram') as send, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            with patch('sys.argv', ['telegram_setup.py', 'routes']):
                telegram_setup.main()
            self.assertNotIn('candle-patterns:', output.getvalue())
            self.assertIn('crypto.pin-bars:', output.getvalue())
            send.assert_not_called()

    def test_every_asset_type_uses_its_existing_pinbar_group(self):
        self.routes('-333')
        cases={'crypto':'-333','forex':'-444','stock':'-777','stocks':'-777',
               'equity':'-777','equities':'-777','etf':'-777','index':'-888',
               'commodity':'-888','futures':'-888','unknown':'-888'}
        for market,chat in cases.items():
            with self.subTest(market=market):
                event='notification:candle-patterns:'+market
                with self.store.connect() as db:
                    self.assertTrue(routing.remember_candle_pattern(db,event,market))
                self.assertEqual(routing.select(self.store,event,'-111'),(chat,''))

    def test_missing_market_recovers_configured_type_before_using_other(self):
        self.routes('-333')
        with self.store.connect() as db:
            config=dict(assets=[dict(id='TEST',market='stock',provider='csv')])
            db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
            self.assertTrue(routing.remember_candle_pattern(db,self.event,'unknown',
                            signal=dict(symbol='TEST',source='csv:configured:TEST')))
        self.assertEqual(routing.select(self.store,self.event,'-111'),('-777',''))

    def test_migration_preserves_evolved_dispatcher_and_strategy_choices(self):
        with self.store.connect() as db:
            original_api = db.execute("SELECT pg_get_functiondef('bot_runtime.api(uuid,text,jsonb)'::regprocedure)").fetchone()[0]
            original_validator = db.execute("SELECT pg_get_functiondef('public.dashboard_validate_scan_strategies(jsonb)'::regprocedure)").fetchone()[0]
            # Simulate an installed dispatcher with later strategies and wrappers,
            # before this migration is first applied.
            start = original_api.index("IF path='/api/candle-patterns' THEN")
            end = original_api.index("ELSIF path='/api/assets' THEN", start)
            evolved = (original_api[:start] + "IF path='/api/assets' THEN" +
                       original_api[end + len("ELSIF path='/api/assets' THEN"):])
            evolved = evolved.replace("IF path='/api/assets' THEN",
                "IF path='/api/trend-pin-bars' THEN RETURN '{\"preserved\":true}'::jsonb; ELSIF path='/api/assets' THEN")
            validator = original_validator.replace("'candle-patterns',", '')
            validator = re.sub(r'(s\s+NOT\s+IN\s*\()', r"\1'trend-pin-bars',", validator, flags=re.I)
            try:
                db.execute(evolved)
                db.execute(validator)
                db.execute(Path('cloud/candle-patterns.sql').read_text(), prepare=False)
                definition = db.execute("SELECT pg_get_functiondef('bot_runtime.api(uuid,text,jsonb)'::regprocedure)").fetchone()[0]
                self.assertIn("IF path='/api/trend-pin-bars' THEN RETURN", definition)
                db.execute("SELECT public.dashboard_validate_scan_strategies('{\"scan_strategies\":[\"trend-pin-bars\",\"candle-patterns\"]}')")
                db.execute('SET LOCAL ROLE authenticated')
                db.execute("SELECT set_config('test.auth_uid','00000000-0000-0000-0000-000000000001',true)")
                result = db.execute("SELECT public.dashboard_api('00000000-0000-0000-0000-000000000002','/api/trend-pin-bars')").fetchone()[0]
                self.assertEqual(result, {'preserved': True})
                result = db.execute("SELECT public.dashboard_api('00000000-0000-0000-0000-000000000002','/api/candle-patterns')").fetchone()[0]
                self.assertEqual(result['strategy'], 'candle-patterns')
            finally:
                db.execute('RESET ROLE')
                db.execute(original_api)
                db.execute(original_validator)


if __name__ == '__main__':
    unittest.main()
