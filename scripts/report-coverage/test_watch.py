from types import SimpleNamespace as Obj
import sys
import unittest

from unittest.mock import patch
from contextlib import nullcontext
import alert_followups as group
import main_demo_followups as private
from crypto_watch import freeze, outcome, STEP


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
                    w=dict(source="exact",kind=kind,direction=side,cursor_at=b.start,payload=dict(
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

    def test_recovery(self):
        bars=[bar(i) for i in range(15)]
        def watch():
            return dict(paused=private.MISSING_ATR,kind='rsi',direction='bullish',
                        payload=dict(parent_at=15*STEP,reference=100))
        w=watch()
        self.assertTrue(private.restore([w],bars[1:],15*STEP,set())[0]['paused'])
        self.assertTrue(private.restore([w],bars,16*STEP,set())[0]['paused'])
        for candle,hits in [(bar(15),set()),(bar(15,97,100),set()),
                            (bar(15,99,100),{(16*STEP,'bullish')})]:
            self.assertEqual(private.restore([watch()],bars+[candle],16*STEP,hits),[])
        active=private.restore([w],bars+[bar(15,99,100)],16*STEP,set())
        self.assertNotIn('paused',active[0])
        self.assertTrue(private.advance([bar(16)],active,{},set())[1])

    def test_group(self):
        for age in (0,600000,600001,-1):
            queries=[]
            b=bar(15,100,100.5)
            p=dict(parent_at=b.start,parent_open_at=0,reference=100,asset=dict(
                market='crypto',id='STRK'),timeframe='1h',parent_event='root')
            def execute(sql,args):
                queries.append((sql,args))
                return Obj(fetchall=lambda:[('x','rsi','exact','bullish',p,'g',b.start)],
                           fetchone=lambda:('g',True) if 'enabled' in sql else None)
            store=Obj(connect=lambda:nullcontext(Obj(execute=execute)))
            modules=dict(scanner=Obj(minimum_history=lambda _:100,detect=None),
                         telegram_routing=Obj(market_group=lambda m:m))
            with patch.dict(sys.modules,modules),patch.object(group.time,'time',return_value=(b.end+age)/1000):
                group.process(store,['x'],[bar(i) for i in range(15)]+[b],{},b.end+age)
            def rows(fragment):
                return [a for sql,a in queries if fragment in sql]
            if 0<=age<=600000:
                key=rows('INSERT INTO notification_queue')[0][0]
                self.assertEqual(rows('INSERT INTO bot_runtime.signal_aliases')[0][2],['root'])
                self.assertIn('notification:'+key,rows('INSERT INTO bot_runtime.signal_alias_keys')[0][1])
                self.assertEqual(rows('SET event=')[0][0],key)
                self.assertTrue(any(a[2:4]==('exact','5m') for _,a in queries))
            else:
                self.assertFalse(rows('INSERT INTO'))
                self.assertEqual(rows('SET status=')[0][0],'cancelled')


if __name__=='__main__':
    unittest.main()
