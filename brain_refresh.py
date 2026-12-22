"""Bounded, receipt-backed score edits. No new messages or callback polling."""
import json
import re
import uuid

import brain_cards
from telegram_checklist import bot_key, keyboard
from telegram_dismissal import DismissibleMessage


def refresh(store, token, card, control, api, snapshot=None):
    """Try one accepted card using the Done callback captured at send time.

    The injected editor must never send a new message. A caller can retry the
    same revision after a lost response. Serialization is shared with Done/Undo.
    """
    from postgres_store import assert_worker
    match = re.fullmatch(r'(cl|dismiss):done:([a-f0-9]{32})', control)
    if (not match and control != 'plain') or not brain_cards.feedback():
        return 'unsupported'
    kind, key = match.groups() if match else ('plain',None)
    bot = bot_key(token)
    assert_worker(store)
    # Persist the new callback identity BEFORE any edit. A callback can arrive
    # before the API returns, or after a successful edit whose reply was lost.
    with store.connect() as db:
        row = db.execute("""SELECT c.chat,d.message_id,c.personal,brain_cards.machine(c.signal_id)
            FROM brain_cards.cards c JOIN bot_runtime.telegram_delivery d
            ON d.id=c.delivery AND d.owner=c.attempt
            WHERE c.bot=%s AND c.id=%s AND c.shown=5 AND c.rule_version=%s AND d.accepted=1 AND d.message_id>0""",
            (bot,card,brain_cards.PROVISIONAL)).fetchone()
        if not row:
            return 'unavailable'
        chat, message, personal, decision = row
        if not decision:
            return 'waiting'
        score, version = decision.get('score'), decision.get('version')
        if type(score) is not int or not 1 <= score <= 10 or not isinstance(version,str) or not version:
            return 'unavailable'
        db.execute("""INSERT INTO brain_cards.revisions(id,card,shown,rule_version)
            VALUES(%s,%s,%s,%s) ON CONFLICT(card) DO NOTHING""",(uuid.uuid4().hex,card,score,version))
        revision, score, version = db.execute("""SELECT id,shown,rule_version FROM brain_cards.revisions
            WHERE card=%s""",(card,)).fetchone()
    new = 'r' + revision
    with store.connect() as db:
        if kind == 'plain':
            if personal is not None or not snapshot:
                return 'unavailable'
            original = dict(snapshot)
            overflow = original.pop('_rating_badge',None) == '5/10 …'
        elif kind == 'cl':
            row = db.execute("""SELECT original,done FROM telegram_checklist
                WHERE id=%s AND bot=%s AND chat=%s AND message_id=%s FOR UPDATE SKIP LOCKED""",
                (key,bot,chat,message)).fetchone()
            if not row or row[1] or personal is not None:
                return 'inactive'
            original = json.loads(row[0])
            if original.pop('_rating_key',None) != card:
                return 'stale'
            overflow = original.pop('_rating_badge',None) == '5/10 …'
        else:
            row = db.execute("""SELECT state FROM telegram_personal_messages
                WHERE id=%s AND bot=%s FOR UPDATE SKIP LOCKED""",(key,bot)).fetchone()
            if not row:
                return 'inactive'
            item = DismissibleMessage.restore(json.loads(row[0]))
            if item.phase in ('deleted','completed'):
                return 'dismissed'
            if (item.phase != 'active' or str(item.chat_id) != chat or
                    item.message_id != message or item.user_id != personal):
                return 'inactive'
            if item.extra_keyboard[-1:] == brain_cards.buttons(card):
                overflow = False
            elif item.extra_keyboard[-1:] == brain_cards.buttons(card,'5/10 …'):
                overflow = True
            else:
                return 'stale'
            original = item.original
        field = 'caption' if 'caption' in original else 'text'
        text = original[field]
        if not overflow:
            # In-flight messages can still have the previous release's label.
            for suffix in ('\n\nScore · 5/10 …','\nScore 5/10 …',
                           '\n\nBrain · 5/10 …','\nBrain 5/10 …','\n5/10 …'):
                if text.endswith(suffix):
                    text = text[:-len(suffix)]
                    break
            else:
                return 'stale'
        original[field], badge = brain_cards.decorate(text,score,1024 if field=='caption' else 4096)
        if kind == 'plain':
            markup = dict(inline_keyboard=brain_cards.buttons(new,badge))
        elif kind == 'cl':
            markup = keyboard(key)
            markup['inline_keyboard'].extend(brain_cards.buttons(new,badge))
        else:
            item.extra_keyboard[-1:] = brain_cards.buttons(new,badge)
            markup = item.keyboard()
        assert_worker(store)
        api(token, 'editMessageCaption' if field=='caption' else 'editMessageText',
            dict(original,chat_id=chat,message_id=message,reply_markup=markup))
        if kind == 'cl':
            original['_rating_key'] = new
            if badge:
                original['_rating_badge'] = badge
            db.execute('UPDATE telegram_checklist SET original=%s WHERE id=%s',(json.dumps(original),key))
        elif kind == 'dismiss':
            db.execute('UPDATE telegram_personal_messages SET state=%s WHERE id=%s',
                       (json.dumps(item.snapshot()),key))
    return 'updated'


def tick(store, token, api):
    """Lease one due job. A crashed worker can be replaced after 60 seconds."""
    from telegram_checklist import TelegramHTTPError
    from postgres_store import WorkerOwned, RETRYABLE, assert_worker
    if not brain_cards.feedback():
        return None
    assert_worker(store)
    with store.connect() as db:
        job = db.execute("""WITH chosen AS (
            SELECT j.card FROM brain_cards.refresh_jobs j JOIN brain_cards.cards c ON c.id=j.card
            WHERE c.bot=%s AND j.finished IS NULL AND j.due<=clock_timestamp()
            ORDER BY j.due LIMIT 1 FOR UPDATE OF j SKIP LOCKED)
            UPDATE brain_cards.refresh_jobs j SET attempts=attempts+1,
              due=clock_timestamp()+interval '60 seconds'
            FROM chosen WHERE j.card=chosen.card
            RETURNING j.card,j.control,j.snapshot,j.attempts,j.expires<=clock_timestamp()""",
            (bot_key(token),)).fetchone()
    if not job:
        return None
    card, control, snapshot, attempt, expired = job
    delay = min(30, 2**min(attempt+1,5))
    pause = 0
    try:
        result = ('expired' if expired or attempt>24 else
                  refresh(store,token,card,control,api,snapshot))
    except WorkerOwned:
        raise
    except TelegramHTTPError as exc:
        if exc.code == 429:
            pause = max(1,exc.retry_after or 30)
            delay = max(delay,pause)
        result = 'retry' if exc.code in (408,429) or exc.code>=500 else 'rejected'
    except (RuntimeError, OSError, *RETRYABLE):
        result = 'retry'
    except (ValueError, TypeError, KeyError, AttributeError):
        result = 'invalid'
    final = result not in ('waiting','inactive','retry')
    if not final and attempt >= 24:
        result, final = 'expired', True
    with store.connect() as db:
        db.execute("""UPDATE brain_cards.refresh_jobs SET result=%s,
            finished=CASE WHEN %s THEN clock_timestamp() END,
            snapshot=CASE WHEN %s THEN NULL ELSE snapshot END,
            due=least(expires,clock_timestamp()+%s*interval '1 second')
            WHERE card=%s AND attempts=%s AND finished IS NULL""",
            (result,final,final,delay,card,attempt))
        if pause:
            db.execute("""UPDATE brain_cards.refresh_jobs j
                SET due=greatest(due,clock_timestamp()+%s*interval '1 second')
                FROM brain_cards.cards c WHERE c.id=j.card AND c.bot=%s AND j.finished IS NULL""",
                (pause,bot_key(token)))
    return result, pause


def worker(store, token, dry_run, stop):
    from local_settings import delivery_dry_run
    from telegram_checklist import api
    from postgres_store import WorkerOwned
    while not stop.is_set() and brain_cards.feedback():
        try:
            outcome = None if delivery_dry_run(store,dry_run) else tick(store,token,api)
            stop.wait(max(1,outcome[1]) if outcome else 2)
        except WorkerOwned:
            # This optional lane must never stop the scanner.
            return
        except Exception:
            print('Score refresh unavailable. Retrying in 30 seconds.',flush=True)
            stop.wait(30)
