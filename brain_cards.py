"""Presentation and private feedback only. No scan, broker or delivery decisions."""
from functools import partial
import json
import os
import re
import uuid

from telegram_checklist import bot_key
from postgres_store import WorkerOwned


PROVISIONAL = 'pending-5-v1'


def enabled():
    return os.getenv('BRAIN_SIGNAL_CARDS') == '1'


def feedback():
    return enabled() and os.getenv('BRAIN_CARD_FEEDBACK') == '1'


def sender(store, send, event, payload, key):
    if not enabled():
        return send
    prefix = (key or '').partition(':')[0]
    tables = {'pin-bars':'pin_bar_signals', 'trend-pin-bars':'trend_pin_bar_signals',
              'bb-pin-bars':'bb_pin_bar_signals', 'rsi-pb':'rsi_pb_signals', 'ma-cross':'ma_cross_signals'}
    unknown = partial(send, rating_status='unknown')
    try:
        from signal_contract import signal_event
        if prefix in tables and ':' in key:
            with store.connect() as db:
                row = db.execute(f'SELECT payload FROM {tables[prefix]} WHERE id=%s',
                                 (key.split(':', 1)[1],)).fetchone()
            if not row:
                return unknown
            payload, strategy = json.loads(row[0]), prefix
        elif not key and event.startswith('divergence:'):
            if not payload:
                return unknown
            strategy = 'rsi'
        else:
            return send
        sid = signal_event(strategy, payload)['signal_id']
        return partial(send, rating_id=sid)
    except WorkerOwned:
        raise
    except Exception:
        # Optional metadata must not cause a delivery retry.
        return unknown


def buttons(key, badge=None):
    return [[dict(text=f'{label} · {badge}' if badge else label, callback_data=f'br:{code}:{key}')
             for label, code in [('👍 Good','g'), ('👎 Bad','b')]]]


def decorate(text, score, limit, pending=False):
    from telegram_formatting import utf16_length
    label = '5/10 …' if pending else f'{score}/10'
    for prefix in ('\n\nScore · ', '\nScore ', '\n'):
        if utf16_length(text + prefix + label) <= limit:
            return text + prefix + label, None
    # At capacity put the label in the existing buttons, never cut the alert.
    return text, label


def prepare(store, token, chat, personal, sid, receipt, text, limit):
    score, key, version = 5, None, PROVISIONAL
    wants_feedback = feedback() and receipt is not None
    candidate = None
    try:
        with store.connect() as db:
            db.execute("SET LOCAL statement_timeout='500ms'")
            evidence, = db.execute('SELECT brain_cards.machine(%s)', (sid,)).fetchone()
            if (evidence and type(evidence.get('score')) is int and 1 <= evidence['score'] <= 10
                    and isinstance(evidence.get('version'),str) and evidence['version']):
                score, version = evidence['score'], evidence['version']
            if wants_feedback:
                candidate = uuid.uuid4().hex
                db.execute("""INSERT INTO brain_cards.cards
                    (id,bot,chat,personal,signal_id,delivery,attempt,shown,rule_version)
                    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (candidate, bot_key(token), str(chat), personal or None, sid, *receipt, score, version))
        key = candidate
    except WorkerOwned:
        raise
    except Exception:
        key = None
    decorated, badge = decorate(text, score, limit, version == PROVISIONAL)
    if badge and not key:
        return text, None, None, None
    return decorated, key, score, version


def record(db, token, query):
    match = re.fullmatch(r'br:([gb]):(r?)([a-f0-9]{32})', query.get('data', ''))
    msg = query.get('message') or {}
    actor = (query.get('from') or {}).get('id')
    message = msg.get('message_id')
    chat = (msg.get('chat') or {}).get('id')
    if (not match or not query.get('id') or type(actor) is not int or
            type(message) is not int or type(chat) is not int or message <= 0):
        return 'Unavailable'
    choice = 1 if match[1] == 'g' else -1
    bot = bot_key(token)
    card, revision = match[3], None
    if match[2]:
        revision = match[3]
        target = db.execute("SELECT card FROM brain_cards.revisions WHERE id=%s",(revision,)).fetchone()
        if not target:
            return 'Unavailable'
        card = target[0]
    row = db.execute("""SELECT d.accepted,d.message_id FROM brain_cards.cards c
        JOIN brain_cards.profiles p ON p.bot=c.bot AND p.actor=%s AND p.enabled
        JOIN bot_runtime.telegram_delivery d ON d.id=c.delivery AND d.owner=c.attempt
        WHERE c.id=%s AND c.bot=%s AND c.chat=%s AND (c.personal IS NULL OR c.personal=p.actor)
          AND (d.accepted=1 OR d.locked_until>extract(epoch FROM clock_timestamp()))""",
        (actor, card, bot, str(chat))).fetchone()
    if not row or (row[0] and row[1] != message):
        return 'Unavailable'
    inserted = db.execute("""INSERT INTO brain_cards.clicks(bot,callback,card,actor,message,choice,revision)
        VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING seq""",
        (bot, query['id'], card, actor, message, choice, revision)).fetchone()
    if not inserted:
        return 'Already received'
    if not row[0]:
        return 'Pending delivery confirmation'
    return 'Saved privately · Good' if choice == 1 else 'Saved privately · Bad'


def callback(store, token, query, api):
    from postgres_store import assert_worker
    assert_worker(store)
    with store.connect() as db:
        answer = record(db, token, query)
    try:
        api(token, 'answerCallbackQuery', dict(callback_query_id=query['id'], text=answer))
    except RuntimeError:
        # A stale Telegram toast must never block offset advancement after commit.
        pass
