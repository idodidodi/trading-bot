"""Presentation and private feedback only. No scan, broker or delivery decisions."""
from functools import partial
import json
import os
import re
import uuid

from telegram_checklist import bot_key
from postgres_store import WorkerOwned


def enabled():
    return os.getenv('BRAIN_SIGNAL_CARDS') == '1'


def feedback():
    return enabled() and os.getenv('BRAIN_CARD_FEEDBACK') == '1'


def sender(store, send, event, payload, key):
    if not enabled():
        return send
    try:
        from signal_contract import signal_event
        if key and key.startswith('pin-bars:'):
            with store.connect() as db:
                row = db.execute('SELECT payload FROM pin_bar_signals WHERE id=%s',
                                 (key.split(':', 1)[1],)).fetchone()
            if not row:
                return send
            payload, strategy = json.loads(row[0]), 'pin-bars'
        elif not key and event.startswith('divergence:') and payload:
            strategy = 'rsi'
        else:
            return send
        sid = signal_event(strategy, payload)['signal_id']
        return partial(send, rating_id=sid)
    except WorkerOwned:
        raise
    except Exception:
        # Optional metadata must not cause a delivery retry.
        return send


def buttons(key):
    return [[dict(text=label, callback_data=f'br:{code}:{key}')
             for label, code in [('👍 Good','g'), ('👎 Bad','b')]]]


def prepare(store, token, chat, personal, sid, receipt, text, limit):
    from telegram_formatting import utf16_length
    score, key, version = None, None, None
    wants_feedback = feedback() and receipt is not None
    candidate = None
    try:
        with store.connect() as db:
            db.execute("SET LOCAL statement_timeout='500ms'")
            evidence, = db.execute('SELECT brain_cards.machine(%s)', (sid,)).fetchone()
            if evidence:
                score, version = evidence['score'], evidence['version']
            if score is not None and (type(score) is not int or not 1 <= score <= 10):
                score, version = None, None
            if wants_feedback and utf16_length(text + '\n\nBrain · ' + (
                    'Unscored' if score is None else f'{score}/10')) <= limit:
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
    label = 'Unscored' if score is None else f'{score}/10'
    decorated = text + '\n\nBrain · ' + label
    if utf16_length(decorated) > limit:
        return text, None, None, None
    return decorated, key, score, version


def record(db, token, query):
    match = re.fullmatch(r'br:([gb]):([a-f0-9]{32})', query.get('data', ''))
    msg = query.get('message') or {}
    actor = (query.get('from') or {}).get('id')
    message = msg.get('message_id')
    chat = (msg.get('chat') or {}).get('id')
    if (not match or not query.get('id') or type(actor) is not int or
            type(message) is not int or type(chat) is not int or message <= 0):
        return 'Unavailable'
    choice = 1 if match[1] == 'g' else -1
    bot = bot_key(token)
    row = db.execute("""SELECT d.accepted,d.message_id FROM brain_cards.cards c
        JOIN brain_cards.profiles p ON p.bot=c.bot AND p.actor=%s AND p.enabled
        JOIN bot_runtime.telegram_delivery d ON d.id=c.delivery AND d.owner=c.attempt
        WHERE c.id=%s AND c.bot=%s AND c.chat=%s AND (c.personal IS NULL OR c.personal=p.actor)
          AND (d.accepted=1 OR d.locked_until>extract(epoch FROM clock_timestamp()))""",
        (actor, match[2], bot, str(chat))).fetchone()
    if not row or (row[0] and row[1] != message):
        return 'Unavailable'
    inserted = db.execute("""INSERT INTO brain_cards.clicks(bot,callback,card,actor,message,choice)
        VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING seq""",
        (bot, query['id'], match[2], actor, message, choice)).fetchone()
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
