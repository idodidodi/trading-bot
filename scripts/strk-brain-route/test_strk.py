from strk_brain_pb import candidates,FEED
import unittest


class Source(unittest.TestCase):
    def test_boundary(self):
        t=28800000
        p=dict(open=100,close=101,high=102,low=94,pivot_closed_at=t-3600000,confirmed_at=t,
               source=FEED,market='crypto',direction='bullish',timeframe='1h',
               pivot_candle={'end':t-3600000,'close':100})
        s=dict(timeframe='1h',occurred_at=t,direction='bullish',evidence=p)
        class DB:
            def execute(self,*args):
                return self
            def fetchall(self):
                return [('id',s)]
        self.assertEqual(candidates(DB(),1,t+599999)[0]['parents'][0]['payload']['pinbar_direction'],'bullish')
        self.assertFalse(candidates(DB(),1,t+600000))
        self.assertFalse(candidates(DB(),t-3600000,t))
        for key,value in [('source','STRK/USD'),('direction','bearish'),('low',99),('pivot_closed_at',0)]:
            prior=p[key]
            p[key]=value
            self.assertFalse(candidates(DB(),1,t))
            p[key]=prior
        p.update(timeframe='4h',direction='bearish',pivot_closed_at=t-14400000,pivot_candle={'end':t-14400000,'close':100})
        s.update(timeframe='4h',direction='bearish')
        self.assertEqual(candidates(DB(),1,t)[0]['parents'][0]['payload']['pinbar_relation'],'opposite')
