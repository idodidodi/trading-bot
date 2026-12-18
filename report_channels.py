"""Transport for private report downloads, Telegram summaries and Gmail."""
from email.message import EmailMessage
import hashlib
import hmac
import json
import os
import re
import smtplib
import ssl
import time
import urllib.request

ORIGIN = ('https://family-periodic-reports.pages.dev'
          if os.getenv('REPORT_PAGES_GATEWAY') == 'true'
          else 'https://family-periodic-reports.idodidodi.workers.dev')
REPORT_AGENT = 'FamilyTradingBot/1.0.6'
SENDER = 'idoayal449@gmail.com'
RECIPIENTS = ('idodidodi@gmail.com', 'moayal@gmail.com')


def signed(name, data, method, expiry):
    secret = os.environ['REPORT_SIGNING_KEY'].encode()
    if len(secret) < 32 or not re.fullmatch(r'[a-z0-9-]+\.(?:pdf|html)', name):
        raise ValueError('Invalid report signing configuration')
    path = '/' + hashlib.sha256(data).hexdigest() + '/' + name
    signature = hmac.new(secret, f'{method}\n{path}\n{expiry}'.encode(), 'sha256').hexdigest()
    return f'{ORIGIN}{path}?e={expiry}', signature


def link(name, data, created):
    url, signature = signed(name, data, 'GET', int(created) + 30*86400)
    return url + '&s=' + signature


def publish(name, data, url):
    # The Worker checks the SHA-256 in the object key against the received bytes.
    target, signature = signed(name, data, 'PUT', int(time.time()) + 300)
    req = urllib.request.Request(target, data, method='PUT', headers={
        'User-Agent':REPORT_AGENT, 'Content-Type':('text/html' if name.endswith('.html') else 'application/pdf'), 'X-Report-Signature':signature})
    with urllib.request.urlopen(req, timeout=15) as response:
        if response.status != 204:
            raise ValueError('Report upload failed')
    with urllib.request.urlopen(urllib.request.Request(url, method='HEAD', headers={'User-Agent':REPORT_AGENT}), timeout=15) as response:
        if response.status != 200 or int(response.headers['Content-Length']) != len(data):
            raise ValueError('Report verification failed')


def telegram(store, batch, body):
    from telegram_delivery import deliver
    chat = os.environ['TELEGRAM_STOCK_REPORT_CHAT_ID'].strip()
    if not re.fullmatch(r'-[1-9][0-9]*', chat):
        raise ValueError('Dedicated report group required')

    def send(token, chat_id, text, silent=False, **kwargs):
        payload = dict(chat_id=chat_id, text=body, parse_mode='HTML',
                       disable_notification=silent, link_preview_options={'is_disabled':True})
        req = urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage',
            json.dumps(payload).encode(), headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)['result']['message_id']

    # Keep signed links out of the durable activity log.
    deliver(store, os.environ['TELEGRAM_BOT_TOKEN'], chat, 'Periodic stock reports',
            'report-digest:' + batch, send)


def email(batch, subject, body, attachments, recipients, *, html):
    msg = EmailMessage()
    msg['From'], msg['To'], msg['Subject'] = SENDER, ', '.join(RECIPIENTS), subject
    msg['Message-ID'] = f'<periodic-{batch}@gmail.com>'
    msg.set_content(body)
    msg.add_alternative(html, subtype="html")
    for name, data in attachments:
        msg.add_attachment(data, maintype='text', subtype='plain', filename=name)
    with smtplib.SMTP_SSL('smtp.gmail.com', 465, context=ssl.create_default_context(), timeout=20) as smtp:
        smtp.login(SENDER, ''.join(os.environ['LINUX_MAILER_APP_CODE'].split()))
        refused = smtp.send_message(msg, from_addr=SENDER, to_addrs=recipients)
        return [address for address in recipients if address not in refused]
