"""Native parent bounds and legacy-watch recovery; no live effects."""
import json
import unittest
from datetime import datetime
from unittest.mock import Mock
import alert_followups as f


def at(text):
    return int(datetime.fromisoformat(text).timestamp()*1000)


class ParentTimes(unittest.TestCase):
    def setUp(self):
        self.open=at('2026-12-09T07:00:00+02:00')
        self.close=at('2026-12-09T08:00:00+02:00')
        self.track=dict(id='watch',kind='pin-bars',source='kraken:Kraken:XRP/USD',direction='bullish',
            payload=dict(asset={'id':'XRPUSD'},parent_at=self.close,parent_open_at=self.open,
                timeframe='1h',reference=.78692,low=.78461,high=.787,parent_event='notification:pin-bars:parent'))
        self.parent=dict(source=self.track['source'],symbol=self.track['source'],timeframe='1h',
            direction='bullish',confirmed_at=self.close,candle_at=self.open,pivot2=self.open)
        self.signal=dict(direction='bullish',confirmed_at=at('2026-12-09T08:35:00+02:00'),price2=.78521)

    def test_xrp_open_and_close_are_explicit(self):
        text=f.message([self.track],self.signal)
        self.assertIn('Open: 09 Dec 2026 07:00 Israel',text)
        self.assertIn('Close: 09 Dec 2026 08:00 Israel',text)
        self.assertIn('Price: 0.78692',text)
        self.assertIn('-0.217%',text)

    def test_short_four_hour_session_not_inferred(self):
        p=self.track['payload'];p.update(timeframe='4h',parent_open_at=at('2026-12-09T20:30:00+02:00'),parent_at=at('2026-12-09T23:00:00+02:00'))
        self.assertIn('Open: 09 Dec 2026 20:30 Israel · Close: 09 Dec 2026 23:00 Israel',f.message([self.track],self.signal))

    def test_cross_date_is_unambiguous(self):
        self.track['payload'].update(parent_open_at=at('2026-12-08T23:00:00+02:00'),parent_at=at('2026-12-09T00:00:00+02:00'))
        text=f.message([self.track],self.signal)
        self.assertIn('Open: 08 Dec 2026 23:00 Israel · Close: 09 Dec 2026 00:00 Israel',text)

    def test_new_registration_stores_native_open_for_both_kinds(self):
        for kind in ('rsi','pin-bars'):
            db=Mock();db.execute.return_value.fetchone.side_effect=[('table',),('-123',0)]
            signal=self.parent | dict(price2=.78692,close=.78692,low=.78461,high=.787,
                signal_status='provisional',alert_timing='pivot_close')
            f.register(db,kind,signal,dict(id='XRPUSD',provider='kraken',exchange='Kraken',symbol='XRP/USD'))
            payload=json.loads(db.execute.call_args.args[1][4])
            self.assertEqual(payload['parent_open_at'],self.open)
            self.assertEqual(payload['parent_at'],self.close)

    def test_old_watch_recovers_exact_pinbar_or_rsi(self):
        for kind in ('pin-bars','rsi'):
            self.track['kind']=kind;self.track['payload'].pop('parent_open_at',None)
            db=Mock();db.execute.return_value.fetchone.return_value=(json.dumps(self.parent),)
            f.recover_parent_opening(db,self.track)
            self.assertEqual(self.track['payload']['parent_open_at'],self.open)
            self.assertIn('UPDATE alert_followup_tracks',db.execute.call_args.args[0])

    def test_missing_or_wrong_parent_is_not_guessed(self):
        for row in (None,(json.dumps(self.parent | dict(source='other')),)):
            self.track['kind']='pin-bars';self.track['payload'].pop('parent_open_at',None)
            db=Mock();db.execute.return_value.fetchone.return_value=row
            f.recover_parent_opening(db,self.track)
            self.assertNotIn('parent_open_at',self.track['payload'])
            self.assertIn('Open: unavailable · Close: 09 Dec 2026 08:00 Israel',f.message([self.track],self.signal))

    def test_known_open_requires_no_lookup(self):
        db=Mock();f.recover_parent_opening(db,self.track);db.execute.assert_not_called()

    def test_invalid_parent_boundaries_not_displayed_as_valid_open(self):
        for value in (None,0,self.close,self.close+1):
            self.assertIsNone(f.parent_opening('pin-bars',{'candle_at':value},self.close))

    def test_combined_message_fits_telegram_limit(self):
        text=f.message([self.track]*100,self.signal,{'watch':'https://t.me/c/1234567890/123456789'})
        self.assertLessEqual(len(text),4096)
        self.assertIn('90 earlier parents',text)


if __name__=='__main__':unittest.main()
