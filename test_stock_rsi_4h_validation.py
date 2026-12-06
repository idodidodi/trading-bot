"""No database, network, worker startup or Telegram effects in these tests."""
import copy
import json
import unittest
from unittest.mock import patch, Mock
from scanner import Candle
import stock_rsi_watch as w
import stock_rsi_runtime as runtime
from test_stock_rsi_watch import cycle, signal

class ValidationTests(unittest.TestCase):
    def setup_watch(self, direction='bullish', frame='weekly'):
        c,now=cycle(frame);s=w.admit(c,'TEST',signal(c['period_start'],direction),now)
        return c,s,now

    def observe(self,c,s,now,frame,close=True):
        bar=Candle(now,now+w.MINUTES[frame]*60000,100,102,94,95)
        sig=signal(now,s['direction'])
        w.lower_observation(c,s,frame,bar,[sig],now)
        if close:w.lower_observation(c,s,frame,bar,[sig],bar.end)
        return bar,sig

    def test_4h_validation_both_directions_no_entry_events_or_quota(self):
        for direction in w.DIRECTIONS:
            c,s,now=self.setup_watch(direction)
            self.observe(c,s,now,'4h')
            self.assertEqual([e['kind'] for e in c['events']],['higher'])
            self.assertEqual(next(iter(s['matches'].values()))['state'],'validated')
            self.assertFalse(s['counted']);self.assertEqual(c['counts'][direction],0)

    def test_allowed_frames_ready_without_4h_and_with_validation_context(self):
        for frame in w.READY_FRAMES:
            for validated in (False,True):
                c,s,now=self.setup_watch()
                if validated:self.observe(c,s,now,'4h')
                self.observe(c,s,now+4*3600000,frame)
                ready=[e for e in c['events'] if e['kind']=='ready']
                self.assertEqual(len(ready),1);self.assertEqual(ready[0]['lower'],frame)
                self.assertEqual(ready[0]['validation_4h'],validated)
                self.assertEqual(c['counts']['bullish'],1)
                self.assertIn('4h higher-setup validation:',w.message(ready[0]))

    def test_disappearing_or_changed_4h_pair_never_validates(self):
        for changed in (False,True):
            c,s,now=self.setup_watch();bar,sig=self.observe(c,s,now,'4h',False)
            found=[signal(now,first=now-2000000)] if changed else []
            w.lower_observation(c,s,'4h',bar,found,bar.end)
            self.assertEqual(next(iter(s['matches'].values()))['state'],'invalid')
            self.assertEqual(len(c['events']),1)

    def test_legacy_migration_preserves_history_releases_4h_only_quota(self):
        c,s,now=self.setup_watch();self.observe(c,s,now,'4h')
        m=next(iter(s['matches'].values()));m['state']='ready';s['counted']=True;c['counts']['bullish']=1
        history=copy.deepcopy(c['events'])
        w.normalize_ready_roles(c)
        self.assertEqual(m['state'],'validated');self.assertFalse(s['counted'])
        self.assertEqual(c['counts']['bullish'],0);self.assertEqual(c['events'],history)
        self.observe(c,s,now+4*3600000,'15m')
        c=json.loads(json.dumps(c));w.normalize_ready_roles(c)
        self.assertEqual(c['counts']['bullish'],1)
        self.assertEqual(sum(e['kind']=='ready' for e in c['events']),1)

    def test_mixed_legacy_keeps_entry_quota(self):
        c,s,now=self.setup_watch();self.observe(c,s,now,'4h');self.observe(c,s,now,'15m')
        for m in s['matches'].values():m['state']='ready'
        w.normalize_ready_roles(c)
        self.assertTrue(s['counted']);self.assertEqual(c['counts']['bullish'],1)

    def test_pending_legacy_4h_restart_does_not_emit_ready(self):
        c,s,now=self.setup_watch();bar,sig=self.observe(c,s,now,'4h',False)
        c=json.loads(json.dumps(c));w.normalize_ready_roles(c);s=next(iter(c['setups'].values()))
        w.lower_observation(c,s,'4h',bar,[sig],bar.end)
        self.assertEqual(next(iter(s['matches'].values()))['state'],'validated')
        self.assertFalse(any(e['kind']=='ready' for e in c['events']))

    def test_4h_still_observed_after_daily_quota(self):
        c,s,now=self.setup_watch(frame='daily');c['counts']={'bullish':5,'bearish':5}
        self.observe(c,s,now,'4h')
        self.assertEqual(next(iter(s['matches'].values()))['state'],'validated')
        self.assertEqual(c['counts'],{'bullish':5,'bearish':5})

    def test_emit_and_observation_defense(self):
        c,s,now=self.setup_watch();bar,sig=self.observe(c,s,now,'4h')
        w.emit(c,s,'ready',bar.end,match=next(iter(s['matches'].values())))
        w.lower_observation(c,s,'5m',bar,[sig],now)
        self.assertEqual(len(s['matches']),1);self.assertEqual(len(c['events']),1)

    def test_runtime_evaluates_same_cutoff_validation_before_ready(self):
        c,s,now=self.setup_watch();s['closed_checked']=True
        four,sig4=self.observe(c,s,now,'4h',False)
        lower,sig15=self.observe(c,s,four.end-900000,'15m',False)
        # Entry frame intentionally appears first in the provider dictionary.
        histories={'15m':[lower],'4h':[four]}
        with patch('stock_rsi_data.lower_histories',return_value=(histories,[],four.end)), \
             patch('stock_rsi_data.fresh',return_value=True), \
             patch.object(runtime,'signals',side_effect=lambda bars,rules,symbol,frame:[sig4 if frame=='4h' else sig15]):
            runtime.update_tracking(c,four.end+w.DATA_DELAY_MS,{})
        self.assertTrue(next(e for e in c['events'] if e['kind']=='ready')['validation_4h'])

    def test_parent_invalidation_prevents_4h_validation(self):
        c,s,now=self.setup_watch();bar,sig=self.observe(c,s,now,'4h',False)
        w.recheck_parent(c,s,[],now+1)
        w.lower_observation(c,s,'4h',bar,[sig],bar.end)
        self.assertFalse(s['valid']);self.assertEqual(next(iter(s['matches'].values()))['state'],'invalid')

    def test_flush_blocks_legacy_4h_and_unknown_keeps_sent_history(self):
        c,s,now=self.setup_watch();c['events'][0]['delivered']=True
        template=c['events'][0]
        for kind,frame,sent in [('lower','4h',False),('ready','4h',False),('ready','5m',False),('ready','4h',True)]:
            c['events'].append(dict(template,kind=kind,lower=frame,delivered=sent))
        with patch('local_settings.delivery_dry_run',return_value=False),patch('telegram_delivery.deliver') as send,patch.object(runtime,'save'):
            runtime.flush(Mock(),c,'unused',now)
            send.assert_not_called()
        self.assertEqual([e['delivered'] for e in c['events'][1:]],['validation-only','validation-only','unsupported-ready-timeframe',True])

if __name__=='__main__':unittest.main()
