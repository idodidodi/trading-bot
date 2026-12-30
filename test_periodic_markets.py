import json
import os
import sys
import types
import unittest
from unittest.mock import Mock, patch

import periodic_markets as markets
from periodic_markets import DAY, MINUTE
from scanner import Candle
from test_stock_report_schedule import run_at


def bars(day, count=300):
    return [Candle(day-i*DAY, day-(i-1)*DAY, 10,12,9,11) for i in range(count,0,-1)]


class MarketTests(unittest.TestCase):
    def setUp(self):
        self.run_data = run_at('2026-12-30T16:20:00','daily')
        self.day = self.run_data['scheduled_at']//DAY*DAY
        self.assets = {key:dict(id=key,provider=p,symbol=s,exchange='Colmex-MT4',
                           feed_confirmed=True,market='commodity' if key in ('USOIL','XAUUSD') else 'index')
                       for key,(_,p,s) in markets.ASSETS.items()}

    def test_all_five_sources_and_latest_signals_only(self):
        daily = bars(self.day)
        config = json.dumps(self.assets)
        with patch('periodic_markets.colmex',return_value=(daily,[])) as broker, \
             patch('periodic_markets.gold',return_value=(daily,[])) as gold, \
             patch('pin_bars.detect',return_value=[
                 dict(confirmed_at=self.day-DAY,direction='bullish'),
                 dict(confirmed_at=self.day,direction='bearish')]):
            output = markets.section(None,self.assets,self.run_data,self.day/1000)
        self.assertEqual(output.count('Pin Bars bearish'),5)
        self.assertNotIn('bullish',output)
        self.assertEqual([c.args[0]['symbol'] for c in broker.call_args_list],
                         ['USOIL#','GER40#','SPX500#','USDINDEX#'])
        gold.assert_called_once_with(None,'tiingo:Tiingo-UTC:XAU/USD',self.day,None)
        self.assertEqual(config,json.dumps(self.assets))

    def test_source_changes_missing_history_and_disabled(self):
        self.assets['DAX']['provider']='yahoo'
        self.assets['XAUUSD']['enabled']=False
        with patch('periodic_markets.colmex',return_value=(bars(self.day,2),[])) as broker, \
             patch('periodic_markets.gold') as gold:
            output=markets.section(None,self.assets,self.run_data,self.day/1000)
        self.assertEqual(output.count('disabled or source changed'),2)
        self.assertEqual(broker.call_count,3)
        gold.assert_not_called()
        self.assertIn('unavailable (2/',output)
        self.assertNotIn('no matches',output)

    def test_christmas_week_and_nonholiday_stale(self):
        sunday=self.day-3*DAY
        daily=bars(sunday-2*DAY)
        weekly=markets.period_bars(daily,[],dict(frame='weekly'),sunday,None,'DAX')
        self.assertEqual(weekly[-1].start,sunday-6*DAY)
        self.assertEqual(weekly[-1].end,sunday-2*DAY)
        with self.assertRaises(markets.Missing):
            markets.period_bars(daily[:-1],[],dict(frame='weekly'),sunday,None,'SPX')

    def test_provisional_cutoff_and_delay(self):
        end=self.day+16*60*MINUTE
        minutes=[Candle(t,t+MINUTE,10,12,9,11) for t in range(self.day+70*MINUTE,end-10*MINUTE,MINUTE)]
        future=Candle(end,end+MINUTE,10,100,9,11)
        def build(rows):
            return markets.period_bars(bars(self.day),rows,dict(frame='monthly'),self.day,end,'DAX')
        result=build(minutes+[future])
        self.assertEqual(result[-1].high,12)
        self.assertEqual(result[-1].end,end-10*MINUTE)
        with self.assertRaises(markets.Missing):
            build(minutes[:-1])
        with self.assertRaises(markets.Missing):
            build(minutes[:15]+minutes[40:])

    def test_export_revision_policy_and_shift_zero(self):
        now=self.day//1000+3600
        reader=Mock()
        reader.snapshot.return_value=dict(server='test',subscription_revision='1')
        data=dict(schema=1,source='Colmex MT4',exporter_version='2.20',symbol='GER40#',
                  server='test',period_seconds=86400,price_basis='bid',time_basis='broker_server',
                  subscription_revision='1',exported_at_utc=now,count=2,
                  current_bar_server_time=self.day//1000,
                  candles=[[self.day//1000-i*86400,10,12,9,11,1] for i in (1,0)])
        history=Mock()
        history.validate_rows.side_effect=lambda rows,period:rows
        def read(**change):
            reader.read_json.side_effect=[dict(server='test'),data|change]
            return markets.colmex(self.assets['DAX'],now,self.day,None)[0]
        with patch.dict(sys.modules,colmex_mt4=types.SimpleNamespace(history=history)), \
             patch.dict(os.environ,COLMEX_TIME_POLICY='policy',COLMEX_FILES_DIR='files'), \
             patch('colmex_feed.bridge',return_value=reader):
            self.assertEqual(read(),bars(self.day,1))
            history.verify_utc.assert_called_once()
            for change in [dict(server='wrong'),dict(symbol='USOIL#'),dict(subscription_revision='old'),
                           dict(exported_at_utc=now-121),dict(count=1),dict(price_basis='ask')]:
                with self.assertRaises(markets.Missing):
                    read(**change)

    def test_history_outage_does_not_bridge_missing_weeks(self):
        daily=bars(self.day)
        result=markets.period_bars(daily[:-20]+daily[-2:],[],self.run_data,self.day,None,'DAX')
        self.assertEqual(result,daily[-2:])

    def test_simultaneous_frames_use_each_frozen_strategy_set_once(self):
        db=Mock()
        db.execute.return_value.fetchone.return_value=[json.dumps(dict(assets=list(self.assets.values())))]
        runs={}
        for name in ('weekly','monthly'):
            key=name+':2026-11-01'
            job=run_at('2026-11-01T02:00:00',name)
            job['digest_expected']=[key,'custom-stocks:'+key]
            runs[key]=job
            runs['custom-stocks:'+key]=dict(job,report_group={'id':'custom-stocks'})
        with patch('periodic_markets.section',return_value='summary') as section:
            markets.freeze(db,runs,[],self.day/1000)
        self.assertEqual(section.call_count,2)
        self.assertEqual(section.call_args_list[0].args[2]['strategies'],runs['weekly:2026-11-01']['strategies'])
        self.assertIn('pin-bars',section.call_args_list[1].args[2]['strategies'])
        self.assertEqual(sum('periodic_markets' in r for r in runs.values()),2)

    def test_preclose_grace_is_bounded_and_preserves_cutoff(self):
        db=Mock()
        config=[json.dumps(dict(assets=list(self.assets.values())))]
        db.execute.return_value.fetchone.side_effect=[config,None,config]
        job=run_at('2026-12-24T11:00:00','weekly-preclose')
        group={'weekly-preclose:2026-12-24':job}
        cutoff=job['cutoff']
        with patch('periodic_markets.section',return_value='summary') as section:
            self.assertFalse(markets.freeze(db,group,[],cutoff/1000+599))
            section.assert_not_called()
            self.assertTrue(markets.freeze(db,group,[],cutoff/1000+600))
            self.assertEqual(section.call_args.args[2]['cutoff'],cutoff)

    def test_german_holidays_preserve_native_history_without_synthetic_prices(self):
        christmas_eve=self.day-6*DAY
        daily=bars(christmas_eve-365*DAY,2000)+bars(christmas_eve,360)
        weekly=markets.period_bars(daily,[],dict(frame='weekly'),christmas_eve+3*DAY,None,'DAX')
        self.assertEqual(weekly[-1].end,christmas_eve)
        self.assertGreater(len(weekly),300)
        for frame in ('weekly','monthly'):
            result=markets.period_bars(daily,[],dict(frame=frame),christmas_eve,
                                       christmas_eve+16*60*MINUTE,'DAX')
            self.assertGreater(len(result),64)
            self.assertEqual(result[-1].end,christmas_eve)
            with self.assertRaises(markets.Missing):
                markets.period_bars(daily,[],dict(frame=frame),christmas_eve,
                                    christmas_eve+16*60*MINUTE,'SPX')

    def test_oil_replay_requires_contiguous_closed_hours(self):
        times=range(self.day+60*MINUTE,self.day+20*60*MINUTE,60*MINUTE)
        hours=[Candle(t,t+60*MINUTE,10,12,9,11) for t in times]
        cutoff=self.day+19*60*MINUTE
        def monthly(rows):
            return markets.period_bars(bars(self.day),rows,dict(frame='monthly'),self.day,cutoff,'USOIL')
        self.assertEqual(monthly(hours)[-1].end,cutoff)
        with self.assertRaises(markets.Missing):
            monthly(hours[:2]+hours[3:])

    def test_dax_rsi_pb_uses_calendar_following_bar_only(self):
        run=dict(self.run_data,strategies=['rsi-pb'])
        daily=bars(self.day)
        with patch('rsi_pb.setups',return_value=[dict(pivot2=daily[-2].start)]) as setups, \
             patch('rsi_pb.qualify',return_value=dict(confirmed_at=self.day,direction='bullish')) as qualify:
            self.assertIn('bullish',markets.evaluate(self.assets['DAX'],'colmex:Colmex-MT4:GER40#',daily,run))
            qualify.assert_called_once()
            self.assertIn('no matches',markets.evaluate(self.assets['DAX'],'feed',daily[:-2]+daily[-1:],run))
            setups.assert_called_once()
