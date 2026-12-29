"""Offline only. Optionally point SAVED_NEAR at a private local fixture."""
import io
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import near_alerts
import platform_app
from signal_contract import signal_event
import trend_pin_bars as trend

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'brain-swing-caption'))
from verify_caption import decode

AT = 1798527600000
H = 3600000
ASSET = dict(id='NEARUSD', provider='kraken', exchange='Kraken', symbol='PF_NEARUSD', market='crypto')


def candles(sign=1, top=14, step=H):
    prices = [6,7,10,7,4,5,8,12,9,6,7,8,9,10,top,top-.5,top-.6]
    bars = []
    for i, x in enumerate(prices):
        end = AT + (i+1-len(prices))*step
        c = 20 + sign*x
        bars.append(SimpleNamespace(start=end-step, end=end, open=c, close=c, high=c+.1, low=c-.1))
    b = bars[-1]
    b.open = b.close-sign*.1
    if sign == 1:
        b.low -= .5
    else:
        b.high += .5
    return bars


@patch.dict(os.environ, BRAIN_SIGNAL_CARDS='1', BRAIN_CARD_FEEDBACK='1', BRAIN_LATE_SCORES='1')
class Display(unittest.TestCase):
    def send(self, text, label, photo=None):
        identity = dict(_receipt=('fixture','attempt'), signal_alias='C-1H-000450')
        with patch('platform_app.Store') as store, patch('telegram_checklist.enabled', return_value=True), \
                patch('urllib.request.urlopen', return_value=io.StringIO(
                    '{"ok":true,"result":{"chat":{"id":99},"message_id":321}}')) as send:
            db = store.return_value.connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = ({'score':5,'version':'fixture'},)
            platform_app.send_telegram('fake',99,text,source_identity=identity,rating_id='fixture',photo=photo)
            payload = decode(send.call_args.args[0], photo)
        for part in ('Trend: '+label,'ID: C-1H-000450','Score · 5/10'):
            self.assertIn(part,payload['text'])
        for part in ('Good','Bad','Done'):
            self.assertIn(part,str(payload['reply_markup']))
        self.assertNotIn('Wyckoff',payload['text'])
        self.assertLessEqual(len(payload['text'].encode('utf-16-le'))//2,1024 if photo else 4096)

    def test_saved(self):
        s = dict(symbol='NEARUSD',timeframe='1h',close=2.2361,confirmed_at=AT,
                 direction='bullish',setup='trend_pullback',wyckoff=dict(stage='Markup'))
        if os.getenv('SAVED_NEAR'):
            s=json.loads(Path(os.environ['SAVED_NEAR']).read_text())
            self.assertEqual((len(s['chart_candles']),s['wyckoff']['stage']),(24,'Markup'))
        with patch('classic_trend.snapshot',side_effect=AssertionError):
            text=trend.message(s)
        self.assertIn('NEARUSD · 1h · 2.2361',text)
        self.assertIn('29 Dec 2026 09:00 Israel',text)
        self.send(text,'Unavailable',b'photo')

    def test_detector_persistence_and_queue(self):
        for sign,label in [(1,'Uptrend · HH/HL'),(-1,'Downtrend · LH/LL')]:
            for frame,step in [('1h',H),('4h',4*H)]:
                bars=candles(sign,step=step)
                store=MagicMock()
                db=store.connect.return_value.__enter__.return_value
                db.execute.return_value.fetchone.return_value=(bars[-1].start,)
                db.execute.return_value.rowcount=1
                with patch('signal_service.publish') as publish,patch('telegram_routing.remember') as remember:
                    result=trend.scan(store,ASSET,frame,bars,trend.load_rules(),AT)
                self.assertEqual(result['new_signals'],1)
                key,at,raw=next(c.args[1] for c in db.execute.call_args_list if 'INSERT INTO trend_pin_bar_signals' in c.args[0])
                q,text=next(c.args[1] for c in db.execute.call_args_list if 'INSERT INTO notification_queue' in c.args[0])
                self.assertEqual(q,'trend-pin-bars:'+key)
                remember.assert_called_once_with(db,'notification:'+q,'crypto','trend-pin-bars')
                self.assertEqual(publish.call_args.kwargs,dict(alias_route='notification:'+q,origin='live'))
                saved=json.loads(raw)
                self.assertEqual(trend.message(saved),text)
                self.assertNotIn('classic_trend',saved)
                event=signal_event(trend.STRATEGY,saved)
                saved.pop('display_swing')
                self.assertEqual(event,signal_event(trend.STRATEGY,saved))
                self.assertNotIn('vote',text.lower())
                self.send(text,label,b'photo')

    def test_rsi_and_scope(self):
        s=dict(symbol='kraken:Kraken:PF_NEARUSD',direction='bullish',timeframe='1h',
               pivot1=AT-4*H,pivot2=AT-H,confirmed_at=AT,price1=2,price2=1,
               rsi1=25,rsi2=30,band2=1,rules=dict(rsi_period=14,skill_hash='fixture'))
        for sign,label in [(1,'Uptrend · HH/HL'),(-1,'Downtrend · LH/LL')]:
            bars=candles(sign)
            data=near_alerts.annotation(ASSET,bars,AT)
            future=SimpleNamespace(start=AT,end=AT+H,high=999,low=0,close=1)
            self.assertEqual(data,near_alerts.annotation(ASSET,bars+[future],AT))
            self.assertEqual(signal_event('rsi',s),signal_event('rsi',s|data))
            for status in ('confirmed','provisional'):
                p=dict(s,signal_status=status)
                self.assertEqual(platform_app.signal_alert_event(p),platform_app.signal_alert_event(p|data))
                self.send(platform_app.message(p|data),label)
        self.assertEqual(near_alerts.annotation(dict(id='OTHER'),bars,AT),{})
        self.assertNotIn('Trend:',platform_app.message(s))
        for strategy in ('pin-bars','bb-pin-bars','ma-cross'):
            self.assertEqual(set(near_alerts.annotation(ASSET,bars,AT,strategy=strategy)),{'wyckoff'})
        self.assertEqual(set(near_alerts.annotation(dict(id='OTHER'),bars,AT,strategy='trend-pin-bars')),{'display_swing'})

    def test_neutral_and_missing(self):
        for bars,label in [(candles(top=11),'Neutral'),(candles()[-3:],'Unavailable'),(candles()[:-1],'Unavailable')]:
            data=near_alerts.annotation(ASSET,bars,AT)
            self.assertEqual(near_alerts.swing_line(dict(data,confirmed_at=AT)),'\nTrend: '+label)
        value=near_alerts.annotation(ASSET,candles(),AT)['display_swing']
        for invalid in (None,dict(value,method='other'),dict(value,as_of=AT+1),
                        dict(value,highs=[]),dict(value,swing_ends=[1,2,3,AT+1])):
            self.assertEqual(near_alerts.swing_line(dict(confirmed_at=AT,display_swing=invalid)),'\nTrend: Unavailable')


if __name__=='__main__':
    unittest.main()
