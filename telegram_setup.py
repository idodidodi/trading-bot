"""Local chat-ID lookup or explicit test message; never prints the bot token."""
import argparse
import json
import os
import urllib.error
import urllib.request
from platform_app import load_env, send_telegram, telegram_connection_error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['chats', 'test', 'routes'])
    from telegram_routing import ROUTES
    targets = parser.add_mutually_exclusive_group()
    targets.add_argument('--route', choices=ROUTES)
    targets.add_argument('--all', action='store_true')
    args = parser.parse_args()
    if args.command != 'test' and (args.route or args.all):
        parser.error('--route and --all require test')
    load_env()
    if args.command == 'routes' or (args.command == 'test' and (args.route or args.all)):
        from platform_app import ROOT, Store
        from runtime_env import data_directory
        from telegram_routing import read, refresh
        store = Store()
        try:
            refresh(store)
        except (RuntimeError, ValueError):
            print('Cloud routing unavailable; using cached destinations.')
        routing = read(store)
        routes = routing['routes']
        general = routes['general'] or os.environ.get('TELEGRAM_CHAT_ID', '')
        if args.command == 'routes':
            print('Routing revision:', routing['revision'])
            for route in ROUTES:
                fallback = '' if route in ('other-signals', 'candle-patterns') else general
                print(f'{route}: {routes[route] or fallback or "not configured"}' + (' (General fallback)' if route != 'general' and not routes[route] and fallback else ''))
            return
    token = os.environ.get('TELEGRAM_BOT_TOKEN', '')
    if not token:
        raise SystemExit('Add TELEGRAM_BOT_TOKEN to .env first.')
    if args.command == 'test' and (args.route or args.all):
        for route in ROUTES if args.all else [args.route]:
            chat = routes[route] or ('' if route in ('other-signals', 'candle-patterns') else general)
            if not chat:
                raise SystemExit(f'No destination configured for {route}.')
            try:
                send_telegram(token, chat, f'Trading signal platform: Telegram connection test ({route}).')
            except RuntimeError as exc:
                raise SystemExit(f'{route}: {exc}') from None
            print(f'{route}: Telegram test message sent.')
        return
    if args.command == 'test':
        from platform_app import ROOT, Store
        from runtime_env import data_directory
        from telegram_routing import read
        chat_id = read(Store())['routes']['general'] or os.environ.get('TELEGRAM_CHAT_ID', '')
        if not chat_id:
            raise SystemExit('Add TELEGRAM_CHAT_ID to .env first.')
        try:
            send_telegram(token, chat_id, 'Trading signal platform: Telegram connection test.')
        except RuntimeError as exc:
            raise SystemExit(str(exc)) from None
        print('Telegram test message sent.')
        return
    req = urllib.request.Request(f'https://api.telegram.org/bot{token}/getUpdates', data=b'{}', headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        raise SystemExit(f'Telegram HTTP {exc.code}; check token/access. Token omitted.') from None
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SystemExit(telegram_connection_error(exc)) from None
    if not result.get('ok'):
        raise SystemExit('Telegram rejected getUpdates.')
    chats = {}
    for update in result.get('result', []):
        event = update.get('message') or update.get('channel_post') or update.get('my_chat_member') or {}
        chat = event.get('chat', {})
        if 'id' in chat:
            chats[chat['id']] = chat.get('title') or chat.get('first_name') or chat.get('type')
    for chat_id, name in chats.items():
        print(f'{chat_id}: {name}')
    if not chats:
        print('No recent chats. Open the bot and press Start, or send /start@YourBot in your group, then retry. A bot already using Telegram webhooks cannot use getUpdates.')


if __name__ == '__main__':
    main()
