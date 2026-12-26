"""Offline checks against the staged Linux scanner. No credentials or database."""
from email.parser import BytesParser
import io
import json
import os
import unittest
from unittest.mock import MagicMock, patch

import brain_refresh
import pin_bars
import platform_app
import telegram_checklist
from telegram_dismissal import DismissibleMessage


AT = 1798308000000
SNAP = dict(method='swing-2-v1', as_of=AT, stage='Downtrend',
            highs=[2.2891, 2.2849], lows=[2.2251, 2.2076])


def render(trend, side='bearish'):
    return pin_bars.message(dict(direction=side, symbol='NEARUSD', timeframe='1h',
                                 source='kraken:Kraken:PF_NEARUSD', close=2.2177,
                                 confirmed_at=AT, classic_trend=trend,
                                 wyckoff={'stage': 'Unclear', 'volume_available': True}))


def decode(request, photo):
    if not photo:
        return json.loads(request.data)
    raw = ('Content-Type: ' + request.get_header('Content-type') + '\r\n\r\n').encode()
    parts = BytesParser().parsebytes(raw + request.data).get_payload()
    fields = {p.get_param('name', header='content-disposition'):
              p.get_payload(decode=True).decode() for p in parts}
    return dict(text=fields['caption'], entities=json.loads(fields['caption_entities']),
                reply_markup=json.loads(fields['reply_markup']))


@patch.dict(os.environ, BRAIN_SIGNAL_CARDS='1', BRAIN_CARD_FEEDBACK='1', BRAIN_LATE_SCORES='1')
class CaptionTests(unittest.TestCase):
    def test_missing_or_invalid(self):
        for trend in (None, {}, [], dict(SNAP, method='other'), dict(SNAP, as_of=AT-1),
                      dict(SNAP, stage='Markup'), dict(SNAP, stage=None)):
            self.assertIn('Trend: Unavailable\n', render(trend))
            self.assertNotIn('Wyckoff', render(trend))
        self.assertIn('Trend: Downtrend\n', render(dict(SNAP, highs=None)))
        self.assertIn('Trend: Downtrend\n', render(dict(SNAP, lows=[1, 2])))
        self.assertIn('Trend: Neutral\n', render(dict(SNAP, stage='Neutral')))

    def test_frozen_swing_producer(self):
        from classic_trend import snapshot
        from types import SimpleNamespace
        for sign, label in [(1, 'Uptrend · HH/HL'), (-1, 'Downtrend · LH/LL')]:
            prices = [6, 7, 10, 7, 4, 5, 8, 12, 9, 6, 7, 8]
            bars = [SimpleNamespace(high=20+sign*x+1, low=20+sign*x-1, end=AT+(i-11)*3600000)
                    for i, x in enumerate(prices)]
            trend = snapshot(bars, AT)
            with patch('classic_trend.snapshot', side_effect=AssertionError):
                self.assertIn('Trend: '+label, render(trend))

    def test_committed_score_at_send(self):
        identity = {'_receipt': ('fixture', 'attempt')}
        version = 'numeric-swing-priority-v5'
        with patch('platform_app.Store') as store, patch('telegram_checklist.enabled', return_value=False), \
                patch('urllib.request.urlopen', return_value=io.StringIO(
                    '{"ok":true,"result":{"message_id":322}}')) as send:
            db = store.return_value.connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = ({'score': 4, 'version': version},)
            mid = platform_app.send_telegram('fake', 99, render(SNAP, 'bullish'),
                source_identity=identity, rating_id='signal')
            payload = decode(send.call_args.args[0], None)
            self.assertEqual(mid, 322)
            self.assertIn('Trend: Downtrend · LH/LL', payload['text'])
            self.assertTrue(payload['text'].endswith('Score · 4/10'))
            self.assertNotIn('_late', identity)
            self.assertEqual(identity['brain_rule_version'], version)

    def test_delivery_payloads(self):
        up = dict(SNAP, stage='Uptrend', highs=[1, 2], lows=[0.5, 1])
        for trend, label in [(up, 'Uptrend · HH/HL'), (SNAP, 'Downtrend · LH/LL'),
                             (dict(SNAP, stage='Neutral'), 'Neutral'), (None, 'Unavailable')]:
            for side in ('bullish', 'bearish'):
                for photo in (None, b'fake-image'):
                    for personal in (None, 42):
                        with self.subTest(label=label, side=side, photo=bool(photo), personal=personal):
                            self.check_send(trend, label, side, photo, personal)

    def check_send(self, trend, label, side, photo, personal):
        identity = {'_receipt': ('fixture', 'attempt')}
        comment = [{'text': 'Comment', 'callback_data': 'fixture:comment'}]
        with patch('platform_app.Store') as store, patch('telegram_checklist.enabled', return_value=True), \
                patch('urllib.request.urlopen', return_value=io.StringIO(
                    '{"ok":true,"result":{"chat":{"id":99},"message_id":321}}')) as send:
            db = store.return_value.connect.return_value.__enter__.return_value
            db.execute.return_value.fetchone.return_value = (None,)
            mid = platform_app.send_telegram('fake', 99, render(trend, side),
                source_identity=identity, rating_id='signal', photo=photo,
                dismissal_user_id=personal, dismissal_actions=[comment] if personal else None)
            self.assertEqual(mid, 321)
            send.assert_called_once()
            payload = decode(send.call_args.args[0], photo)
            text = payload['text']
            self.assertIn('Trend: '+label+'\n', text)
            self.assertNotIn('Wyckoff', text)
            self.assertIn('NEARUSD · 1h · Price: 2.2177', text)
            self.assertIn('Provider: Kraken', text)
            self.assertIn('Confirmed: 26 Dec 2026 at 20:00', text)
            self.assertTrue(text.startswith(side.upper()+' Pin-Bars'))
            self.assertTrue(text.endswith('Score · 5/10 …'))
            card, control, _ = identity['_late']
            rows = payload['reply_markup']['inline_keyboard']
            self.assertEqual(rows[0][0]['callback_data'], control)
            self.assertEqual([x['callback_data'] for x in rows[-1]], ['br:g:'+card, 'br:b:'+card])
            if personal:
                self.assertEqual(rows[1], comment)
            bind = db.execute.call_args.args[1]
            saved = json.loads(bind[0]) if personal else None
            if personal:
                self.assertEqual(saved['message_id'], mid)
                self.assertEqual(DismissibleMessage.restore(saved).keyboard(True)
                                 ['inline_keyboard'][0][0]['text'], '↩ Undo')
            else:
                self.assertIn(mid, bind)
                self.assertIn('Undo', telegram_checklist.keyboard(control.split(':')[-1], True)
                              ['inline_keyboard'][0][0]['text'])
            field = 'caption' if photo else 'text'
            original = {field: text, '_rating_key': card}
            version = 'numeric-swing-priority-v5'
            db.execute.return_value.fetchone.side_effect = [
                ('99', mid, personal, {'score': 6, 'version': version}),
                ('a'*32, 6, version),
                (json.dumps(saved),) if personal else (json.dumps(original), False)]
            edit = MagicMock()
            with patch('postgres_store.assert_worker'):
                result = brain_refresh.refresh(store.return_value, 'fake', card, control, edit)
            self.assertEqual(result, 'updated')
            _, method, body = edit.call_args.args
            self.assertEqual(method, 'editMessageCaption' if photo else 'editMessageText')
            self.assertEqual(body['message_id'], mid)
            self.assertEqual(body[field], text.replace('5/10 …', '6/10'))
            revised = body['reply_markup']['inline_keyboard']
            self.assertEqual(rows[:-1], revised[:-1])
            self.assertEqual([x['text'] for x in revised[-1]], ['👍 Good', '👎 Bad'])


if __name__ == '__main__':
    unittest.main()
