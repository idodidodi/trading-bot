"""Deterministic offline tests of causal pattern detection and lifecycle events."""
from dataclasses import dataclass, replace
import copy
import math
import unittest

import candle_patterns as engine


@dataclass(frozen=True)
class Candle:
    start: int
    end: int
    open: float
    high: float
    low: float
    close: float


START = 1704067200000
STEP = 3600000


def history(count=58):
    wave = [0, 2, 4, 5, 4, 2, 0, -1, 0, 1]
    result = []
    for i in range(count):
        price = 100 + i // 10 * 4 + wave[i % 10]
        result.append(Candle(START + i * STEP, START + (i + 1) * STEP,
                             price - .2, price + .4, price - .4, price))
    return result


def append(bars, opening, high, low, close):
    start = bars[-1].end
    return bars + [Candle(start, start + STEP, opening, high, low, close)]


def mirror(bars):
    return [replace(b, open=300 - b.open, high=300 - b.low,
                    low=300 - b.high, close=300 - b.close) for b in bars]


def hammer():
    return append(history(), 119.5, 120.6, 117, 120.5)


def shooting_star():
    return append(history(54), 124.5, 127.5, 123.4, 123.5)


def engulfing():
    return append(append(history(54), 124, 125.3, 123.7, 125),
                  125.2, 125.4, 122.4, 122.5)


class CandlePatternTests(unittest.TestCase):
    def setUp(self):
        self.rules = engine.load_rules()

    def detect(self, bars, timeframe='1h'):
        return engine.detect(bars, self.rules, 'csv:test:X', 'X', timeframe)

    def setup_events(self, bars, at):
        return [s for s in self.detect(bars) if s['candle_at'] == at]

    def test_hammer_and_shooting_star_pullbacks_both_directions(self):
        bars = hammer()
        for transform, direction, name in ((lambda b: b, 'bullish', 'Hammer'),
                                            (mirror, 'bearish', 'Shooting Star')):
            with self.subTest(direction=direction):
                candidate = self.setup_events(transform(bars), bars[-1].start)
                self.assertEqual(len(candidate), 1)
                self.assertEqual(candidate[0]['stage'], 'candidate')
                self.assertEqual(candidate[0]['direction'], direction)
                self.assertEqual(candidate[0]['pattern_names'], [name])
                self.assertEqual(candidate[0]['setup_type'], 'pullback_continuation')
                future = append(bars, 120.5, 121.3, 119.4, 121)
                events = self.setup_events(transform(future), bars[-1].start)
                self.assertEqual([e['stage'] for e in events], ['candidate', 'confirmed'])
                confirmed = events[-1]
                self.assertEqual(confirmed['confirmation_kind'], 'pattern_break')
                self.assertEqual(confirmed['confirmation_at'], future[-1].end)
                self.assertEqual(confirmed['pattern_closed_at'], bars[-1].end)
                self.assertIn('Pattern: ' + name, engine.message(confirmed))
                self.assertIn('Israel time', engine.message(confirmed))
                self.assertIn('4h trend: Unavailable', engine.message(confirmed))

    def test_reversal_followthrough_does_not_confirm_structure(self):
        bars = shooting_star()
        follow = append(bars, 123.5, 124, 121.5, 122)
        confirmed = append(follow, 122, 122.2, 113, 114)
        for transform, direction, name in ((lambda b: b, 'bearish', 'Shooting Star'),
                                            (mirror, 'bullish', 'Hammer')):
            events = self.setup_events(transform(follow), bars[-1].start)
            self.assertEqual([e['stage'] for e in events], ['candidate'])
            self.assertEqual(events[0]['setup_type'], 'reversal')
            self.assertEqual(events[0]['pattern_names'], [name])
            events = self.setup_events(transform(confirmed), bars[-1].start)
            self.assertEqual([e['stage'] for e in events], ['candidate', 'confirmed'])
            self.assertEqual(events[-1]['direction'], direction)
            self.assertEqual(events[-1]['confirmation_kind'], 'structure_break')
            self.assertEqual(events[-1]['followthrough_at'], follow[-1].end)
            self.assertIn('STRUCTURE BREAK CONFIRMED', engine.message(events[-1]))
            self.assertIn('Pattern: ' + name, engine.message(events[-1]))

    def test_engulfing_bodies_not_wicks_and_prior_baseline(self):
        bars = engulfing()
        # Prior high exceeds current high: body engulfment is still sufficient.
        bars[-2] = replace(bars[-2], high=126)
        for transform, name in ((lambda b: b, 'Bearish Engulfing'), (mirror, 'Bullish Engulfing')):
            event = self.setup_events(transform(bars), bars[-1].start)[0]
            self.assertEqual(event['pattern_names'], [name])
            self.assertEqual(event['pattern_candles'], 2)
            self.assertEqual(event['context']['as_of'], bars[-3].end)
            prior = engine.trend_context(transform(bars[:-2]), self.rules)
            self.assertEqual(event['atr'], prior['atr'])
            self.assertLessEqual(event['context']['last_high']['available_at'], bars[-2].start)
            self.assertLessEqual(event['context']['last_low']['available_at'], bars[-2].start)

    def test_overlapping_patterns_grouped_once(self):
        bars = append(append(history(57), 120, 120.3, 118.9, 119),
                      118.9, 120.2, 115.9, 120.1)
        event = self.setup_events(bars, bars[-1].start)
        self.assertEqual(len(event), 1)
        self.assertEqual(event[0]['pattern_names'], ['Bullish Engulfing', 'Hammer'])
        self.assertEqual(event[0]['pattern_candles'], 2)
        future = append(bars, 120.1, 121.2, 119, 121)
        events = self.setup_events(future, bars[-1].start)
        self.assertEqual([e['stage'] for e in events], ['candidate', 'confirmed'])
        self.assertIn('Pattern: Bullish Engulfing + Hammer', engine.message(events[-1]))
        self.assertEqual(events[0]['setup_id'], events[1]['setup_id'])
        self.assertNotEqual(events[0]['event_id'], events[1]['event_id'])

    def test_strong_breakout_needs_next_close_hold(self):
        bars = append(history(), 123, 128.1, 122.9, 128)
        for transform, name in ((lambda b: b, 'Strong Bullish Candle'),
                                (mirror, 'Strong Bearish Candle')):
            candidate = self.setup_events(transform(bars), bars[-1].start)[0]
            self.assertEqual(candidate['pattern_names'], [name])
            self.assertEqual(candidate['stage'], 'candidate')
            self.assertEqual(candidate['setup_type'], 'breakout_continuation')
            passed = append(bars, 128, 128.2, 125.7, 126)
            events = self.setup_events(transform(passed), bars[-1].start)
            self.assertEqual([e['stage'] for e in events], ['candidate', 'confirmed'])
            self.assertEqual(events[-1]['confirmation_kind'], 'breakout_hold')
            failed = append(bars, 128, 128.2, 123.7, 124)
            events = self.setup_events(transform(failed), bars[-1].start)
            self.assertEqual([e['stage'] for e in events], ['candidate', 'expired'])
            self.assertNotIn('Marubozu', engine.message(candidate))

    def test_invalidation_dominates_confirmation_and_stays_terminal(self):
        bars = hammer()
        ambiguous = append(bars, 120.5, 122, 116, 121)
        later = append(ambiguous, 121, 125, 120, 124)
        for transform in (lambda b: b, mirror):
            events = self.setup_events(transform(later), bars[-1].start)
            self.assertEqual([e['stage'] for e in events], ['candidate', 'invalidated'])
            self.assertEqual(events[-1]['event_at'], ambiguous[-1].end)

    def test_confirmation_levels_are_strict_and_extreme_touch_is_not_breach(self):
        bars = hammer()
        touched = append(bars, 119.5, 120.6, 117, 120.6)
        self.assertEqual([e['stage'] for e in self.setup_events(touched, bars[-1].start)], ['candidate'])
        passed = append(touched, 120, 121.1, 119.5, 121)
        self.assertEqual([e['stage'] for e in self.setup_events(passed, bars[-1].start)], ['candidate', 'confirmed'])

    def test_expiration_three_and_six_bars(self):
        for fixture, count, prices in ((hammer, 3, (119.8, 120.5, 119, 120)),
                                       (shooting_star, 6, (124, 125, 123, 124))):
            bars = fixture()
            at = bars[-1].start
            for i in range(count):
                bars = append(bars, *prices)
                events = self.setup_events(bars, at)
                self.assertEqual([e['stage'] for e in events], ['candidate'] if i < count - 1 else ['candidate', 'expired'])
            # Expiration is final even if a much later candle crosses the level.
            bars = append(bars, prices[-1], 126, 110, 115)
            self.assertEqual([e['stage'] for e in self.setup_events(bars, at)], ['candidate', 'expired'])

    def test_every_prefix_has_identical_past_events(self):
        bars = append(append(hammer(), 120.5, 121.3, 119.4, 121), 121, 133, 120, 132)
        all_events = self.detect(bars)
        for length in range(50, len(bars) + 1):
            prefix = bars[:length]
            self.assertEqual(self.detect(prefix), [e for e in all_events if e['event_at'] <= prefix[-1].end])
        changed_future = bars + [replace(bars[-1], start=bars[-1].end, end=bars[-1].end + STEP, high=999, close=900)]
        self.assertEqual(all_events, [e for e in self.detect(changed_future) if e['event_at'] <= bars[-1].end])

    def test_pivot_discovery_delay_and_equal_highs(self):
        bars = history(56)
        before = engine.trend_context(bars[:-1], self.rules)
        after = engine.trend_context(bars, self.rules)
        self.assertNotEqual(before['last_high']['pivot_at'], bars[53].start)
        self.assertEqual(after['last_high']['pivot_at'], bars[53].start)
        self.assertEqual(after['last_high']['available_at'], bars[55].end)
        bars[54] = replace(bars[54], high=bars[53].high)
        tied = engine.trend_context(bars, self.rules)
        self.assertNotEqual(tied['last_high']['pivot_at'], bars[53].start)

    def test_broken_protecting_swing_does_not_revive_on_rebound(self):
        bars = history(54)
        self.assertEqual(engine.trend_context(bars)['trend'], 'bullish')
        broken = append(bars, 125, 125.2, 113, 114)
        rebound = append(broken, 114, 125.3, 113.5, 125)
        for transform, prior in ((lambda b: b, 'bullish'), (mirror, 'bearish')):
            context = engine.trend_context(transform(rebound))
            self.assertEqual(context['structure_trend'], prior)
            self.assertEqual(context['trend'], 'mixed')
            self.assertEqual(context['trend_invalidated_at'], rebound[-1].start)
        # No stale bearish reversal after the protecting low already broke.
        stale = append(rebound, 125, 129, 123.9, 124)
        self.assertFalse(self.setup_events(stale, stale[-1].start))

    def test_doji_wrong_context_mixed_and_unsupported_do_not_signal(self):
        bars = hammer()
        doji = bars[:-1] + [replace(bars[-1], open=120.5)]
        self.assertFalse(self.setup_events(doji, doji[-1].start))
        # Same lower-wick shape after a local advance is a Hanging Man, deferred.
        hanging_man = append(history(54), 124.5, 125.6, 121, 125.5)
        self.assertFalse(self.setup_events(hanging_man, hanging_man[-1].start))
        flat = [replace(b, open=100, high=101, low=99, close=100) for b in history()]
        flat = append(flat, 99.5, 100.6, 97, 100.5)
        self.assertEqual(self.detect(flat), [])
        for timeframe in ('5m', '15m', 'daily', 'weekly'):
            self.assertEqual(self.detect(bars, timeframe), [])
        self.assertEqual(self.detect(bars, '4h')[0]['timeframe'], '4h')

    def test_invalid_history_fails_closed(self):
        bars = hammer()
        malformed = (
            replace(bars[-1], close=math.nan), replace(bars[-1], high=math.inf),
            replace(bars[-1], high=100), replace(bars[-1], low=-1),
            replace(bars[-1], end=bars[-1].start),
            replace(bars[-1], start=bars[-2].start),
        )
        for bad in malformed:
            self.assertEqual(self.detect(bars[:-1] + [bad]), [])
        self.assertEqual(self.detect(list(reversed(bars))), [])
        self.assertEqual(self.detect(bars[:50]), [])
        self.assertEqual(engine.trend_context([], self.rules)['trend'], 'unavailable')

    def test_confirmed_reversal_can_occur_at_pattern_close(self):
        bars = engulfing()
        bars[-1] = replace(bars[-1], close=114, low=113.8)
        events = self.setup_events(bars, bars[-1].start)
        self.assertEqual([e['stage'] for e in events], ['candidate', 'confirmed'])
        self.assertEqual(events[-1]['pattern_closed_at'], events[-1]['confirmation_at'])
        self.assertEqual(events[-1]['pattern_names'], ['Bearish Engulfing'])

    def test_forward_metrics_require_complete_horizons(self):
        bars = append(hammer(), 120.5, 121.3, 119.4, 121)
        events = self.setup_events(bars, bars[-2].start)
        self.assertEqual(engine.evaluate(events, bars), [])
        for close in (122, 123, 124):
            bars = append(bars, close - 1, close + .5, close - 1.5, close)
        outcomes = engine.evaluate(events, bars)
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]['horizon'], 3)
        self.assertAlmostEqual(outcomes[0]['directional_return_pct'], 300 / 121)
        self.assertAlmostEqual(outcomes[0]['maximum_favorable_pct'], 350 / 121)
        self.assertAlmostEqual(outcomes[0]['maximum_adverse_pct'], 50 / 121)
        self.assertEqual(outcomes[0]['confirmation_delay_ms'], STEP)

    def test_persisted_candidate_advances_with_frozen_evidence(self):
        bars = hammer()
        candidate = self.setup_events(bars, bars[-1].start)[0]
        original = copy.deepcopy(candidate)
        future = append(bars, 120.5, 121.3, 119.4, 121)
        # The provider window may no longer contain enough history to recreate
        # any indicators. Its next close still resolves the saved candidate.
        rolling = future[-1:]
        self.assertEqual(self.detect(rolling), [])
        terminal = engine.advance(candidate, rolling)
        expected = self.setup_events(future, bars[-1].start)[-1]
        self.assertEqual(terminal, expected)
        self.assertEqual(candidate, original)
        self.assertEqual(terminal['atr'], original['atr'])
        self.assertEqual(terminal['context'], original['context'])
        # Different current indicator/rule values cannot refit this candidate.
        self.rules['fast'] = 7
        self.rules['followthrough_bars'] = 1
        self.assertEqual(engine.advance(candidate, rolling), terminal)
        self.assertEqual(engine.advance(candidate, future), terminal)

    def test_setup_identity_survives_reclassification_of_same_anchor(self):
        bars = hammer()
        index = len(bars) - 1
        features = engine._features(bars, self.rules)
        shapes = engine._shapes(bars, index, features, self.rules)
        continuation = engine._setup(bars, index, shapes, features, self.rules,
                                     'csv:test:X', 'X', '1h')
        # Model rediscovered context from a different rolling window. The same
        # anchor/direction must retain its ID even if its interpretation flips.
        rediscovered = copy.deepcopy(features)
        rediscovered[index - 1]['trend'] = 'bearish'
        reversal = engine._setup(bars, index, shapes, rediscovered, self.rules,
                                 'csv:test:X', 'X', '1h')
        self.assertEqual(continuation['setup_type'], 'pullback_continuation')
        self.assertEqual(reversal['setup_type'], 'reversal')
        self.assertEqual(continuation['setup_id'], reversal['setup_id'])
        self.assertEqual(continuation['candle_at'], reversal['candle_at'])
        self.assertEqual(continuation['pattern_names'], reversal['pattern_names'])

    def test_advance_matches_replay_for_every_terminal_case(self):
        cases = []
        base = hammer()
        cases.append(append(base, 120.5, 122, 116, 121))
        waiting = base
        for _ in range(4):
            waiting = append(waiting, 119.8, 120.5, 119, 120)
        cases.append(waiting)
        same_close = engulfing()
        same_close[-1] = replace(same_close[-1], close=114, low=113.8)
        cases.append(same_close)
        for bars in cases:
            events = self.detect(bars)
            for candidate in (e for e in events if e['stage'] == 'candidate'):
                following = [b for b in bars if b.start >= candidate['pattern_closed_at']]
                terminal = engine.advance(candidate, following)
                expected = [e for e in events if e['setup_id'] == candidate['setup_id'] and e['stage'] != 'candidate']
                self.assertEqual([] if terminal is None else [terminal], expected)


if __name__ == '__main__':
    unittest.main()
