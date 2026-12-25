from types import SimpleNamespace as Obj
import sys
import unittest
from pathlib import Path

sys.modules.setdefault('signal_volume',Obj())
import alert_followups as group
import main_demo_followups as private
from crypto_watch import freeze, outcome, STEP
from classic_trend import snapshot
from brain.numeric import rate, CANDIDATE_POLICY


def bar(i, low=99, high=101):
    return Obj(start=i*STEP,end=(i+1)*STEP,low=low,high=high,close=(high+low)/2)


class Rules(unittest.TestCase):
    def test_atr(self):
        p = dict(parent_at=15*STEP)
        bars = [bar(i) for i in range(15)]
        self.assertFalse(freeze(p,bars[1:]))
        self.assertFalse(freeze(p,bars[:6]+bars[7:]+[bar(15)]))
        self.assertTrue(freeze(p,bars+[bar(15,0,200)]))
        self.assertEqual(p['atr5'],'2')
        self.assertTrue(freeze(p,[]))
        self.assertEqual(p['atr5'],'2')
        p = dict(parent_at=16*STEP)
        self.assertTrue(freeze(p,bars+[bar(15,98,102)]))
        self.assertAlmostEqual(float(p['atr5']),30/14)

    def test_watches(self):
        for side in ('bullish','bearish'):
            for kind in ('pin-bars','rsi'):
                for low, high, status in [(98,100,'cancelled'),(98,101,'cancelled'),
                                          (99,100.5,'triggered'),(99,100.49,'active')]:
                    b=bar(15,low,high) if side=='bullish' else bar(15,200-high,200-low)
                    w=dict(kind=kind,direction=side,cursor_at=b.start,payload=dict(
                        parent_at=b.start,reference=100,asset=dict(market='crypto'),low=99.9,high=100.1))
                    bars=[bar(i) for i in range(15)]+[b]
                    hits={(b.end,side)} if status=='cancelled' else set()
                    signals=[dict(confirmed_at=t,direction=d) for t,d in hits]
                    self.assertEqual(group.evaluate(w,bars,signals)['status'],status)
                    active, events=private.advance([b],[w],{},hits)
                    self.assertEqual(bool(active),status=='active')
                    self.assertEqual(bool(events),status=='triggered')
                    if events:
                        self.assertEqual(w['payload']['trigger'],'favorable-0.5')
                        self.assertEqual(private.advance([b],active,{},hits),([],{}))
                    if active:
                        self.assertTrue(private.advance([b],active,{}, {(b.end,side)})[1])
                        self.assertEqual(group.evaluate(w,bars,[dict(confirmed_at=b.end,direction=side)])['status'],'triggered')

    def test_trend(self):
        for sign,stage in [(1,'Uptrend'),(-1,'Downtrend')]:
            series=[bar(i,100+sign*x-1,100+sign*x+1) for i,x in enumerate([4,6,8,6,4,2,5,7,10,8,6,4,6,8])]
            end=series[-1].end
            self.assertEqual(snapshot(series,end)['stage'],stage)
            self.assertEqual(snapshot(series,end-STEP)['stage'],'Neutral')
            series.append(bar(len(series),1,200))
            self.assertEqual(snapshot(series,end)['stage'],stage)
            self.assertEqual(snapshot(series,series[-1].end)['stage'],'Neutral')
            for side in ('bullish','bearish'):
                for parent in (None,'RSI'):
                    score=rate('pin-bars',side,parent,stage,CANDIDATE_POLICY)[0]
                    self.assertEqual(score,6 if (side=='bullish')==(sign==1) else 4)
        for stage in ('Neutral','Markup','Markdown',None):
            self.assertEqual(rate('pin-bars','bullish',None,stage,CANDIDATE_POLICY)[0],5)
            self.assertEqual(rate('rsi-pb','bullish',None,stage,CANDIDATE_POLICY)[0],5)


if __name__=='__main__':
    unittest.main()
