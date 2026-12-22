"""Optional Telegram checklist; collapsing preserves a durable Undo action."""
import hashlib
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid


def enabled():
    return os.environ.get('TELEGRAM_CHECKLIST_ENABLED', 'false').lower() == 'true'


def group_dismissal_enabled():
    return os.environ.get('TELEGRAM_GROUP_DISMISSAL_ENABLED', 'false').lower() == 'true'


def keyboard(key, done=False):
    return {'inline_keyboard': [[{'text': '↩ Undo' if done else '✓ Done',
                                 'callback_data': f'cl:{"undo" if done else "done"}:{key}'}]]}


class TelegramHTTPError(RuntimeError):
    def __init__(self, code, retry_after=None):
        super().__init__(f'Telegram checklist HTTP {code}')
        self.code = code
        self.retry_after = retry_after if type(retry_after) is int else None


def api(token, method, body):
    request = urllib.request.Request(f'https://api.telegram.org/bot{token}/{method}',
        data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            result = json.load(exc)
        except Exception:
            result = {}
        if method in ('editMessageText', 'editMessageCaption') and 'message is not modified' in result.get('description', ''):
            return None
        if method == 'deleteMessage' and 'message to delete not found' in result.get('description', '').lower():
            return True
        if method == 'deleteMessage' and "message can't be deleted" in result.get('description', '').lower():
            from telegram_dismissal import MessageCannotBeDeleted
            raise MessageCannotBeDeleted('Telegram cannot delete this message') from None
        if method in ('editMessageText','editMessageCaption'):
            raise TelegramHTTPError(exc.code, (result.get('parameters') or {}).get('retry_after')) from None
        raise RuntimeError(f'Telegram checklist HTTP {exc.code}') from None
    except (OSError, http.client.HTTPException):
        # urllib can expose disconnects and incomplete reads directly instead
        # of wrapping them in URLError. Keep the listener's retry loop alive.
        raise RuntimeError('Telegram checklist connection failed') from None
    except ValueError:
        raise RuntimeError('Telegram checklist invalid response') from None
    if not result.get('ok'):
        raise RuntimeError('Telegram checklist request rejected')
    return result.get('result')


def bot_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


def prepare(store, token, text, entities, caption=False, rating_key=None, rating_badge=None):
    key = uuid.uuid4().hex
    original = {'caption': text, 'caption_entities': entities} if caption else dict(text=text, entities=entities)
    if rating_key:
        original['_rating_key'] = rating_key
        if rating_badge:
            original['_rating_badge'] = rating_badge
    with store.connect() as db:
        db.execute('INSERT INTO telegram_checklist(id,bot,original) VALUES(%s,%s,%s)',
                   (key, bot_key(token), json.dumps(original)))
    return key


def bind(store, key, message):
    with store.connect() as db:
        db.execute('UPDATE telegram_checklist SET chat=%s,message_id=%s WHERE id=%s',
                   (str(message['chat']['id']), message['message_id'], key))


def handle(store, token, query):
    from postgres_store import assert_worker
    match = re.fullmatch(r'cl:(done|undo):([a-f0-9]{32})', query.get('data', ''))
    if not match:
        return
    action, key = match.groups()
    message = query.get('message') or {}
    chat = str(message.get('chat', {}).get('id', ''))
    message_id = message.get('message_id')
    with store.connect() as db:
        row = db.execute('SELECT original,done FROM telegram_checklist WHERE id=%s AND bot=%s AND chat=%s AND message_id=%s FOR UPDATE',
                         (key, bot_key(token), chat, message_id)).fetchone()
        if not row:
            api(token, 'answerCallbackQuery', dict(callback_query_id=query['id'], text='This alert is unavailable.'))
            return
        done = action == 'done'
        original = json.loads(row[0])
        rating_key = original.pop('_rating_key', None)
        badge = original.pop('_rating_badge', None)
        markup = keyboard(key, done)
        if rating_key and not done:
            from brain_cards import buttons, feedback
            if feedback():
                markup['inline_keyboard'].extend(buttons(rating_key, badge))
        body = dict(text='✓ Completed', entities=[]) if done else original
        assert_worker(store)
        method = 'editMessageCaption' if 'caption' in original else 'editMessageText'
        if done and 'caption' in original:
            body = dict(caption='✓ Completed', caption_entities=[])
        api(token, method, dict(chat_id=chat, message_id=message_id,
            **body, reply_markup=markup))
        db.execute('UPDATE telegram_checklist SET done=%s WHERE id=%s', (done, key))
    api(token, 'answerCallbackQuery', dict(callback_query_id=query['id'], text='Completed' if done else 'Restored'))


def worker(store, token, dry_run, stop):
    from postgres_store import WorkerOwned
    delay = 1
    while not stop.is_set():
        try:
            return _worker(store, token, dry_run, stop)
        except WorkerOwned:
            raise
        except RuntimeError as exc:
            # API errors are sanitized in api(); never print credential URLs.
            print(f'Telegram checklist: {exc}; retry in {delay}s', flush=True)
            if stop.wait(delay):
                return
            delay = min(30, delay * 2)


def _worker(store, token, dry_run, stop):
    """Long-poll promptly; keep offsets/deadlines in memory between updates."""
    from local_settings import delivery_dry_run
    from postgres_store import assert_worker
    from telegram_personal import recipients, next_deadline, process
    import brain_cards
    if not token or (not brain_cards.feedback() and not enabled() and not group_dismissal_enabled() and not recipients(store)):
        return
    bot = bot_key(token)
    # Reuse WorkerGuard; no additional database connection is needed.
    assert_worker(store)
    with store.connect() as db:
        row = db.execute('SELECT next_update FROM telegram_checklist_offsets WHERE bot=%s', (bot,)).fetchone()
        modern = bool(db.execute("SELECT to_regclass('bot_runtime.telegram_personal_messages')").fetchone()[0])
    offset = row[0] if row else 0
    due = next_deadline(store, token) if modern else None
    while not stop.is_set():
        if delivery_dry_run(store, dry_run):
            stop.wait(2)
            continue
        # Keep the worker/effects checks before polling/acknowledging updates.
        assert_worker(store)
        if due is not None and time.time() >= due:
            process(store, token)
            due = next_deadline(store, token)
        updates = api(token, 'getUpdates', dict(offset=offset, timeout=0 if due is not None else 10,
                                               allowed_updates=['callback_query']))
        for update in updates:
            query = update.get('callback_query')
            if query:
                if query.get('data', '').startswith('br:'):
                    if brain_cards.feedback():
                        brain_cards.callback(store, token, query, api)
                elif query.get('data', '').startswith(('chase:enter:','chase:exit:','chase:start:','chase:lookback:')):
                    from chasing_runtime import enabled as chasing_enabled, callback
                    if chasing_enabled():callback(store,token,query)
                elif query.get('data', '').startswith('dismiss:'):
                    if modern:
                        process(store, token, query)
                        due = next_deadline(store, token)
                else:
                    handle(store, token, query)
        if updates:
            offset = updates[-1]['update_id'] + 1
            with store.connect() as db:
                db.execute('INSERT INTO telegram_checklist_offsets VALUES(%s,%s) ON CONFLICT(bot) DO UPDATE SET next_update=excluded.next_update',
                           (bot, offset))
        elif due is not None:
            stop.wait(.05)
