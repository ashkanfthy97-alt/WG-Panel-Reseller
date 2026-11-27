"""Panel-managed Telegram bots with the same bounded reseller routes as the UI.

No administrator identity, Telegram administrator registry or shell commands are
used. The panel service owns polling; credentials remain encrypted on disk.
"""
import base64
from contextlib import contextmanager
import hashlib
import hmac
import io
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import threading
import time
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request, session
import requests
from werkzeug.test import Client
from werkzeug.wrappers import Response

from deploy.linux.reseller_store import ResellerStore, RESELLER_CREATION_FEE_TOMAN
from telegram_peer_cards import safe_peer_name, peer_card_caption, bundle_keyboard


class TelegramTokenFilter(logging.Filter):
    def filter(self, record):
        rendered = record.getMessage()
        record.msg = re.sub(r'/bot[0-9]+:[A-Za-z0-9_-]+(?=/|\b)',
                            '/bot[REDACTED]', rendered)
        record.args = ()
        return True


def protect_transport_logs():
    # Filters on origin loggers run before propagation to native debug handlers.
    # Do not change global logger levels while several bots are making requests.
    for name in ('urllib3.connectionpool', 'urllib3.util.retry', 'urllib3.poolmanager',
                 'urllib3.connection', 'requests.packages.urllib3.connectionpool',
                 'httpx', 'httpcore.connection', 'httpcore.http11', 'httpcore.http2'):
        logger = logging.getLogger(name)
        if not any(isinstance(item, TelegramTokenFilter) for item in logger.filters):
            logger.addFilter(TelegramTokenFilter())


class BotError(ValueError):
    """A deliberately secret-free error suitable for the panel."""
    def __init__(self, code, *, retry_after=0):
        super().__init__(code)
        self.code = code
        self.retry_after = min(3600, max(0, int(retry_after or 0)))


def telegram_error_label(error):
    code = getattr(error, 'code', '')
    if isinstance(code, str) and code in {
        'bot_configuration_unavailable', 'bot_conflict', 'invalid_bot_token',
        'telegram_bad_request', 'telegram_conflict', 'telegram_connection_failed',
        'telegram_invalid_token', 'telegram_message_uneditable', 'telegram_miniapp_button_rejected',
        'telegram_rate_limited', 'telegram_response_invalid', 'telegram_unavailable',
    }:
        return code
    return type(error).__name__


def telegram_result(status, value, method=None):
    if not isinstance(value, dict):
        raise BotError('telegram_response_invalid')
    if status == 200 and value.get('ok') is True:
        return value.get('result')
    code = value.get('error_code', status)
    if method == 'getFile' and status == 400 and code == 400:
        description = str(value.get('description') or '').casefold()
        raise BotError('receipt_file_too_large' if 'file is too big' in description else 'receipt_file_unavailable')
    if status in {401, 404} or code in {401, 404}:
        raise BotError('telegram_invalid_token')
    if status == 409 or code == 409:
        raise BotError('telegram_conflict')
    if status == 429 or code == 429:
        parameters = value.get('parameters') or {}
        raise BotError('telegram_rate_limited', retry_after=parameters.get('retry_after', 30))
    if status == 400 and code == 400:
        description = str(value.get('description') or '').casefold().removeprefix('bad request: ')
        if method in {'sendMessage', 'editMessageText'}:
            if description in {'button_url_invalid', 'button_type_invalid', 'web_app_invalid'}:
                raise BotError('telegram_miniapp_button_rejected')
        if method in {'editMessageText', 'editMessageReplyMarkup'}:
            if description == 'message is not modified' or description.startswith('message is not modified:'):
                return True
            if description in {'message to edit not found', "message can't be edited", "message can't be edited by the bot"}:
                raise BotError('telegram_message_uneditable')
        raise BotError('telegram_bad_request')
    raise BotError('telegram_unavailable')


TELEGRAM_METHODS = {'getMe', 'getWebhookInfo', 'getChat', 'getUpdates', 'getFile', 'sendMessage',
                    'sendDocument', 'sendPhoto', 'answerCallbackQuery', 'editMessageText', 'editMessageReplyMarkup',
                    'deleteMessage'}


def telegram_payload(payload):
    return {key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value
            for key, value in (payload or {}).items()}

def reseller_menu_target(row, update, items):
    if not update or len(items)!=1 or 'inline_keyboard' not in items[0].get('reply_markup',{}):
        return None
    callback=update.get('callback_query') or {}
    if not isinstance(callback,dict):
        return None
    message=callback.get('message') or {}
    if not isinstance(message,dict):
        return None
    chat=message.get('chat') or {}
    sender=callback.get('from') or {}
    author=message.get('from') or {}
    message_id=message.get('message_id')
    if not all(isinstance(value,dict) for value in (chat,sender,author)):
        return None
    if (chat.get('type')=='private' and chat.get('id')==row['owner_id'] and sender.get('id')==row['owner_id']
            and not sender.get('is_bot') and author.get('is_bot') is True and author.get('id')==row.get('bot_id')
            and type(message_id) is int and message_id>0 and isinstance(message.get('text'),str)):
        return message_id
    return None


class TelegramTransport:
    def call(self, token, method, payload=None, *, document=None, photo=None, timeout=None):
        protect_transport_logs()
        payload = dict(payload or {})
        filename = payload.pop('filename', 'wireguard.conf')
        if method not in TELEGRAM_METHODS:
            raise BotError('unsupported_telegram_operation')
        try:
            with requests.Session() as client:
                client.trust_env = False
                files = ({'document': (filename, io.BytesIO(document), 'image/png' if filename.lower().endswith('.png') else 'text/plain')}
                         if document is not None else {'photo': (filename if filename.lower().endswith('.png') else 'wireguard.png', io.BytesIO(photo), 'image/png')}
                         if photo is not None else None)
                result = client.post('https://api.telegram.org/bot' + token + '/' + method,
                    data=telegram_payload(payload), files=files,
                    timeout=timeout or (5, 40 if method == 'getUpdates' else 15), allow_redirects=False)
                if len(result.content) > 4 * 1024 * 1024:
                    raise BotError('telegram_response_invalid')
                return telegram_result(result.status_code, result.json(), method)
        except BotError:
            raise
        except requests.RequestException:
            raise BotError('telegram_connection_failed') from None
        except (ValueError, TypeError):
            raise BotError('telegram_response_invalid') from None

    def download_file(self, token, file_id, max_bytes=5*1024*1024):
        """Read a bounded file from Telegram's authenticated file endpoint."""
        if not isinstance(token, str) or not re.fullmatch(r'[1-9][0-9]{4,15}:[A-Za-z0-9_-]{20,120}', token):
            raise BotError('telegram_invalid_token')
        if not isinstance(file_id, str) or not re.fullmatch(r'[!-~]{1,1024}', file_id):
            raise BotError('receipt_file_unavailable')
        if type(max_bytes) is not int or not 0 < max_bytes <= 20*1024*1024:
            raise ValueError('invalid_telegram_file_limit')
        info = self.call(token, 'getFile', {'file_id': file_id}, timeout=(3, 5))
        path = info.get('file_path') if isinstance(info, dict) else None
        size = info.get('file_size') if isinstance(info, dict) else None
        if type(size) is int and size > max_bytes:
            raise BotError('receipt_file_too_large')
        if (not isinstance(path, str) or len(path) > 512
                or not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*(/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*', path)):
            raise BotError('receipt_file_unavailable')

        body = bytearray()
        deadline = time.monotonic() + 12
        try:
            with requests.Session() as client:
                client.trust_env = False
                with client.get('https://api.telegram.org/file/bot' + token + '/' + path,
                                timeout=(3, 5), allow_redirects=False, stream=True,
                                headers={'Accept-Encoding': 'identity'}) as response:
                    if response.status_code == 429:
                        retry_after = response.headers.get('Retry-After', '')
                        delay = int(retry_after) if re.fullmatch(r'[0-9]{1,9}', retry_after) else 30
                        raise BotError('telegram_rate_limited', retry_after=delay)
                    if response.status_code != 200:
                        code = 'telegram_unavailable' if response.status_code >= 500 else 'receipt_file_unavailable'
                        raise BotError(code)
                    length = response.headers.get('Content-Length', '')
                    if re.fullmatch(r'[0-9]{1,20}', length) and int(length) > max_bytes:
                        raise BotError('receipt_file_too_large')
                    for chunk in response.iter_content(chunk_size=64*1024):
                        if time.monotonic() >= deadline:
                            raise BotError('telegram_connection_failed')
                        if len(body) + len(chunk) > max_bytes:
                            raise BotError('receipt_file_too_large')
                        body.extend(chunk)
        except requests.RequestException:
            raise BotError('telegram_connection_failed') from None
        if not body:
            raise BotError('receipt_file_unavailable')
        return bytes(body)


class BotStore:
    def __init__(self, path, secret, *, fernet_key=None):
        self.path = Path(path)
        self.secret = secret
        self.fernet_key = fernet_key

    def cipher(self):
        from cryptography.fernet import Fernet
        if self.fernet_key:
            key = self.fernet_key
        else:
            if not self.secret:
                raise BotError('panel_secret_missing')
            value = self.secret.encode() if isinstance(self.secret, str) else self.secret
            key = base64.urlsafe_b64encode(hmac.new(value,
                b'wg-portal-reseller-bots-v1', hashlib.sha256).digest())
        return Fernet(key.encode() if isinstance(key, str) else key)

    @contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute('''CREATE TABLE IF NOT EXISTS bots (
                reseller_id INTEGER PRIMARY KEY, bot_id INTEGER NOT NULL UNIQUE,
                fingerprint TEXT NOT NULL UNIQUE, token_enc TEXT NOT NULL,
                owner_id INTEGER NOT NULL, username TEXT NOT NULL,
                base_url TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'starting', offset INTEGER NOT NULL DEFAULT 0,
                revision TEXT NOT NULL)''')
            if os.name != 'nt':
                os.chmod(self.path, 0o600)
            yield db
            db.commit()
        finally:
            db.close()

    def rows(self):
        with self.db() as db:
            return [dict(row) for row in db.execute('SELECT * FROM bots WHERE enabled=1')]

    def get(self, account_id):
        with self.db() as db:
            row = db.execute('SELECT * FROM bots WHERE reseller_id=?', (account_id,)).fetchone()
            return dict(row) if row else None

    @staticmethod
    def public(row):
        if not row:
            return {'configured': False, 'enabled': False, 'status': 'not_configured'}
        return {key: row[key] for key in ('enabled', 'username', 'owner_id', 'status')} | {
            'configured': True, 'enabled': bool(row['enabled'])}

    def save(self, account_id, owner_id, token, identity, base_url):
        encrypted = self.cipher().encrypt(token.encode()).decode()
        fingerprint = hashlib.sha256(token.encode()).hexdigest()
        try:
            with self.db() as db:
                previous = db.execute('SELECT * FROM bots WHERE reseller_id=?', (account_id,)).fetchone()
                offset = previous['offset'] if previous and previous['bot_id'] == identity['id'] else 0
                db.execute('''INSERT INTO bots
                    (reseller_id,bot_id,fingerprint,token_enc,owner_id,username,base_url,offset,revision)
                    VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(reseller_id) DO UPDATE SET
                    bot_id=excluded.bot_id,fingerprint=excluded.fingerprint,token_enc=excluded.token_enc,
                    owner_id=excluded.owner_id,username=excluded.username,base_url=excluded.base_url,
                    enabled=1,status='starting',offset=excluded.offset,revision=excluded.revision''',
                    (account_id, identity['id'], fingerprint, encrypted, owner_id, identity['username'],
                     base_url, offset, secrets.token_hex(16)))
        except sqlite3.IntegrityError:
            raise BotError('bot_already_assigned') from None

    def disable(self, account_id):
        # Forget the credential immediately; preserve the bot ID/offset so a
        # later reconnect does not replay already consumed create commands.
        with self.db() as db:
            db.execute("UPDATE bots SET enabled=0,status='disabled',token_enc='',revision=? WHERE reseller_id=?",
                       (secrets.token_hex(16), account_id))

    def progress(self, row, *, offset=None, status=None):
        with self.db() as db:
            if offset is not None:
                db.execute('UPDATE bots SET offset=MAX(offset,?) WHERE reseller_id=? AND revision=?',
                           (offset, row['reseller_id'], row['revision']))
            if status is not None:
                db.execute('UPDATE bots SET status=? WHERE reseller_id=? AND revision=?',
                           (status, row['reseller_id'], row['revision']))


class BotManager:
    def __init__(self, app, database):
        self.app = app
        self.accounts = ResellerStore(database)
        self.store = BotStore(Path(database).with_name('reseller_bots.sqlite3'), app.secret_key,
                              fernet_key=os.environ.get('FERNET_KEY'))
        self.started = False
        self.start_lock = threading.Lock()
        self.prompts = {}
        self.prompt_lock = threading.Lock()
        self.wizards = {}
        self.completed_updates = {}
        self.command_lock = threading.RLock()
        self.command_locks = {}

    def transport(self):
        return self.app.config.get('RESELLER_BOT_TRANSPORT') or TelegramTransport()

    def current(self, row):
        fresh = self.store.get(row['reseller_id'])
        return fresh if fresh and fresh['enabled'] and fresh['revision'] == row['revision'] else None

    def account(self, row):
        value = self.accounts.get(row['reseller_id'])
        return value if value and value.get('active') else None

    def dispatch(self, row, method, path, *, payload=None, operation=None):
        account = self.account(row)
        if not account or not self.current(row):
            return 403, {'error': 'panel_paused'}, b''
        # Fresh WSGI request goes through the real reseller permission, quota,
        # ownership and idempotency checks. It never authenticates as an admin.
        from portal_reseller_native import ResellerSessions
        with self.app.app_context():
            serializer = self.app.session_interface.get_signing_serializer(self.app)
            cookie = serializer.dumps({'reseller_identity': {'id': account['id'],
                'version': account['auth_version']}})
            client = Client(self.app, Response, use_cookies=True)
            client.set_cookie(ResellerSessions.cookie_name, cookie,
                              domain=urlsplit(row['base_url']).hostname)
            headers = {}
            if method not in {'GET', 'HEAD'}:
                initial = client.get('/reseller/api/session', base_url=row['base_url'])
                try:
                    state = initial.get_json(silent=True) or {}
                finally:
                    initial.close()
                if not state.get('csrf') or not state.get('native_csrf'):
                    return 503, {'error': 'csrf_unavailable'}, b''
                headers.update({'Origin':row['base_url'].rstrip('/'), 'X-Reseller-CSRF':state['csrf'],
                                'X-CSRFToken':state['native_csrf']})
            if operation:
                headers['Idempotency-Key'] = operation
            response = client.open(path, method=method,
                json=payload, headers=headers, base_url=row['base_url'])
            try:
                return response.status_code, response.get_json(silent=True), response.get_data()
            finally:
                response.close()

    @staticmethod
    def private_message(row, update):
        callback = update.get('callback_query') or {}
        if not isinstance(callback,dict):
            return None
        message = callback.get('message') or update.get('message') or {}
        if not isinstance(message,dict):
            return None
        sender = callback.get('from') or message.get('from') or {}
        chat = message.get('chat') or {}
        if not isinstance(sender,dict) or not isinstance(chat,dict):
            return None
        return (message if chat.get('type') == 'private' and chat.get('id') == row['owner_id']
                and sender.get('id') == row['owner_id'] and not sender.get('is_bot') else None)

    def callback_id(self, row, update):
        callback = update.get('callback_query') or {}
        if not isinstance(callback,dict):
            return None
        value = callback.get('id')
        # Acknowledge the Telegram spinner even for denied/unknown callbacks;
        # command() separately enforces private owner identity and account scope.
        return value if isinstance(value, str) and 1 <= len(value) <= 256 else None

    @staticmethod
    def peer_keyboard(peer_id):
        return {'inline_keyboard': [[
            {'text': 'کانفیگ / Config', 'callback_data': 'config:' + str(peer_id)},
            {'text': 'QR', 'callback_data': 'qr:' + str(peer_id)}], [
            {'text': 'لینک کاربر / User link', 'callback_data': 'link:' + str(peer_id)},
            {'text': 'نام / تمدید', 'callback_data': 'manage:' + str(peer_id)}]]}

    def peer_exists(self, row, peer_id):
        code, value, _ = self.dispatch(row, 'GET', '/reseller/api/peers')
        return code == 200 and isinstance(value, dict) and any(
            peer.get('id') == peer_id for peer in value.get('peers', []))

    @staticmethod
    def menu(settings=False):
        rows = ([[('💳 اعتبار', 'credit'), ('📡 وضعیت بات', 'status')],[('⬅️ داشبورد', 'back')]] if settings else
                [[('◇ مشتری‌ها و کانفیگ‌ها', 'configs'), ('👥 زیرنماینده‌ها', 'children')],
                 [('➕ ساخت PEER', 'peer'), ('👥 ساخت نماینده', 'child')],
                 [('📦 ساخت انبوه', 'bulk'), ('⚙️ تنظیمات', 'settings')],
                 [('↻ تازه‌سازی', 'back')]])
        return {'inline_keyboard': [[{'text':text,'callback_data':'reseller:'+action} for text,action in items]
                                    for items in rows]}

    def dashboard(self,row):
        code,result,_=self.dispatch(row,'GET','/reseller/api/credit')
        lines=['◇ داشبورد نماینده']
        if code==200 and isinstance(result,dict):
            credit=result.get('credit') or {}
            hours=max(0,int(credit.get('remaining_seconds') or 0))//3600
            lines.extend(['',f'💳 اعتبار: {hours//24} روز و {hours%24} ساعت',
                          f'◇ Peer ثبت‌شده: {credit.get("used_peers",0)}',
                          f'◇ ظرفیت باقی‌مانده: {credit.get("remaining_peers",0)} از {credit.get("max_peers",0)} Peer'])
        return ('messages',[{'text':'\n'.join(lines),'reply_markup':self.menu()}])

    @staticmethod
    def screen(text, rows=()):
        return ('messages',[{'text':text,'reply_markup':{'inline_keyboard':[
            *rows,[{'text':'⬅️ داشبورد','callback_data':'reseller:back'}],
        ]}}])

    def bundle(self, row, peer_id):
        """Read every artifact through ownership-checked native reseller routes."""
        peers_code, peers, _ = self.dispatch(row, 'GET', '/reseller/api/peers')
        peer = next((item for item in peers.get('peers', [])
                     if isinstance(item, dict) and item.get('id') == peer_id), None) if peers_code == 200 and isinstance(peers, dict) else None
        if peer is None:
            return ('text', 'مشتری در دسترس نیست. / Peer unavailable.')
        base = '/reseller/api/peers/' + str(peer_id)
        code, _, config = self.dispatch(row, 'GET', base + '/config')
        if code != 200:
            return ('text', 'کانفیگ در دسترس نیست / Configuration unavailable')
        qr_code, _, qr = self.dispatch(row, 'GET', base + '/qr')
        link_code, link, _ = self.dispatch(row, 'GET', base + '/user-link')
        url = link.get('url') if link_code == 200 and isinstance(link, dict) else None
        name = str(peer.get('name') or 'Peer ' + str(peer_id))
        preview = config.decode('utf-8', errors='replace') if isinstance(config, bytes) else str(config)
        keyboard = bundle_keyboard(peer_id)
        items = [{'method': 'sendDocument', 'document': config,
                  'filename': safe_peer_name(peer_id, name) + '.conf',
                  'caption': peer_card_caption(name, preview, url), 'parse_mode': 'HTML'}]
        if qr_code == 200:
            items.append({'method': 'sendPhoto', 'photo': qr,
                          'filename': safe_peer_name(peer_id, name) + '-QR.png',
                          'caption': peer_card_caption(name, preview, url, qr=True),
                          'parse_mode': 'HTML', 'reply_markup': keyboard})
        else:
            items.append({'method': 'sendMessage', 'text': '⚠️ QR code unavailable. / کد QR در دسترس نیست.',
                          'reply_markup': keyboard})
        return ('delivery', items)

    def command(self, row, update):
        # Serialize state transitions; TTL and credential revision isolate wizards.
        with self.command_lock:
            lock = self.command_locks.setdefault(row['reseller_id'], threading.RLock())
        with lock:
            return self._guided_command(row, update)

    def remember(self, update_key, receipt):
        with self.command_lock:
            if len(self.completed_updates) >= 512:
                self.completed_updates.pop(next(iter(self.completed_updates)))
            self.completed_updates[update_key] = (time.monotonic() + 600, receipt)

    def clear_wizard(self, key):
        with self.command_lock:
            self.wizards.pop(key, None)

    def bulk_answer(self, row, receipt):
        items = [{'method': 'sendMessage', 'text': receipt['summary'], 'reply_markup': self.menu()}]
        for peer_id in receipt['ids']:
            bundle = self.bundle(row, peer_id)
            if bundle[0] == 'delivery':
                items.extend(bundle[1])
        return ('delivery', items)

    def _guided_command(self, row, update):
        message = self.private_message(row, update)
        if message is None or not self.current(row) or not self.account(row):
            return self._legacy_command(row, update)
        now = time.monotonic()
        key = (row['reseller_id'], row['revision'])
        update_key = key + (update.get('update_id'),)
        with self.command_lock:
            for cached, entry in list(self.completed_updates.items()):
                if entry[0] <= now or (cached[0] == key[0] and cached[1] != key[1]):
                    self.completed_updates.pop(cached, None)
            for existing, wizard in list(self.wizards.items()):
                if wizard['expires'] <= now or (existing[0] == key[0] and existing != key):
                    self.wizards.pop(existing, None)
            cached = self.completed_updates.get(update_key)
        if cached:
            receipt = cached[1]
            if isinstance(receipt, dict):
                return self.bulk_answer(row, receipt)
            return self.bundle(row, receipt) if isinstance(receipt, int) else receipt
        text = str(message.get('text') or '').strip()
        if update.get('callback_query'):
            navigation = {'reseller:peer': '➕ ساخت PEER', 'reseller:child': '👥 ساخت نماینده',
                'reseller:bulk': '📦 ساخت انبوه', 'reseller:settings': '⚙️ تنظیمات',
                'reseller:credit': '💳 اعتبار / Credit', 'reseller:configs': '📋 کانفیگ‌ها / Configs',
                'reseller:children': '👥 زیرنماینده‌ها / Children', 'reseller:status': '📡 وضعیت / Status',
                'reseller:back': '⬅️ بازگشت / Back', 'reseller:cancel': '❌ لغو / Cancel'}
            callback_data=update['callback_query'].get('data')
            text=navigation.get(callback_data) if isinstance(callback_data,str) else None
            if text is None:
                self.clear_wizard(key)
                return self._legacy_command(row, update)
            # Reuse the existing validated wizard transitions, never synthesize
            # a mutation from callback payload fields.
            message = {**message, 'text': text, 'from': update['callback_query'].get('from') or {}}
            update = {**update, 'message': message}
            update.pop('callback_query', None)
        if text in {'/cancel', '⬅️ بازگشت / Back', '❌ لغو / Cancel', '/start', '/help'}:
            self.clear_wizard(key)
            self.prompts.pop(key, None)
            return self.dashboard(row)
        if text == '⚙️ تنظیمات':
            self.clear_wizard(key)
            return ('messages', [{'text': 'تنظیمات / Settings', 'reply_markup': self.menu(True)}])
        aliases = {'💳 اعتبار / Credit': '/credit', '📋 کانفیگ‌ها / Configs': '/peers'}
        if text in aliases:
            self.clear_wizard(key)
            changed = dict(update, message=dict(message, text=aliases[text]))
            return self._legacy_command(row, changed)
        if text in {'👥 زیرنماینده‌ها / Children', '📡 وضعیت / Status'}:
            self.clear_wizard(key)
            if text.startswith('📡'):
                return self.screen('✅ پنل و بات فعال هستند')
            code, result, _ = self.dispatch(row, 'GET', '/reseller/api/accounts')
            children = (result or {}).get('accounts', []) if code == 200 else []
            return self.screen('\n'.join(str(child.get('username', ''))[:64] + ' · ' +
                       str(child.get('status', ''))[:24] for child in children[:30]) or 'زیرنماینده‌ای ثبت نشده است.')
        starts = {'➕ ساخت PEER': ('peer', ['name', 'days', 'volume_gb']),
                  '👥 ساخت نماینده': ('child', ['username', 'password']),
                  '📦 ساخت انبوه': ('bulk', ['name_prefix', 'count', 'days', 'volume_gb'])}
        labels = {'name': 'نام Peer / Peer name', 'name_prefix': 'پیشوند نام / Name prefix',
                  'username': 'نام کاربری زیرنماینده / Child username',
                  'password': 'رمز حداقل ۱۲ نویسه / Password, at least 12 characters',
                  'count': 'تعداد ۱ تا ۲۰ / Count 1–20', 'days': 'مدت به روز / Duration in days',
                  'volume_gb': 'حجم به GB / Traffic in GB'}
        if text in starts:
            action, fields = starts[text]
            self.prompts.pop(key, None)
            with self.command_lock:
                self.wizards[key] = {'action': action, 'fields': fields, 'values': {}, 'expires': now + 300,
                                     'operation': 'telegram-update-' + str(row['bot_id']) + '-' + str(update['update_id'])}
            return ('messages', [{'text': labels[fields[0]], 'reply_markup': {
                'inline_keyboard': [[{'text': '❌ لغو / Cancel', 'callback_data': 'reseller:cancel'}]]}}])
        wizard = self.wizards.get(key)
        if wizard and not text.startswith('/'):
            field = wizard['fields'][len(wizard['values'])]
            normalized = text.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789'))
            if field in {'count', 'days', 'volume_gb'}:
                limit = 20 if field == 'count' else 366 if field == 'days' else 100000
                if not re.fullmatch(r'[0-9]{1,6}', normalized) or not 1 <= int(normalized) <= limit:
                    return ('text', 'مقدار معتبر وارد کنید / Enter a valid value: ' + labels[field])
                value = int(normalized)
            else:
                if not text or len(text) > (256 if field == 'password' else 64) or (field == 'password' and len(text) < 12):
                    return ('text', labels[field])
                value = text
            wizard['values'][field] = value
            if len(wizard['values']) < len(wizard['fields']):
                return ('text', labels[wizard['fields'][len(wizard['values'])]])
            action = wizard['action']
            path = '/reseller/api/' + {'peer': 'peers', 'child': 'accounts', 'bulk': 'peers/bulk'}[action]
            try:
                code, result, _ = self.dispatch(row, 'POST', path, payload=wizard['values'], operation=wizard['operation'])
            except Exception:
                # Delivery failures and ambiguous native outcomes are inspected in
                # the panel; never repeat a paid operation under a new key.
                code, result = 503, None
            finally:
                # Password is never echoed or retained in a completed conversation.
                self.clear_wizard(key)
                wizard['values'].pop('password', None)
            answer = ('messages', [{'text': 'عملیات انجام نشد؛ وضعیت را در پنل بررسی کنید / Check the request in your panel',
                                    'reply_markup': self.menu()}])
            if code in {200, 201, 207, 409} and isinstance(result, dict):
                if action == 'peer' and result.get('id'):
                    self.remember(update_key, int(result['id']))
                    return self.bundle(row, int(result['id']))
                if action == 'child' and code in {200, 201}:
                    fee = (result.get('account') or {}).get('creation_fee_toman', RESELLER_CREATION_FEE_TOMAN)
                    formatted_fee = f'{fee:,}'.translate(str.maketrans('0123456789,', '۰۱۲۳۴۵۶۷۸۹٬'))
                    answer = ('messages', [{'text': f'ثبت شد؛ فعال‌سازی پس از تأیید مدیر و پرداخت {formatted_fee} تومان.\n'
                        'برای دریافت شماره کارت: @AshkanfathiOfficial\nRegistered; payment and administrator approval required.',
                        'reply_markup': self.menu()}])
                elif action == 'bulk' and any(name in result for name in ('created', 'failed', 'uncertain')):
                    created = result.get('created') or []
                    receipt = {'ids': [peer['id'] for peer in created[:20]
                                      if isinstance(peer, dict) and type(peer.get('id')) is int],
                               'summary': 'ساخته شد / Created: ' + str(len(created)) +
                               '\nناموفق / Failed: ' + str(len(result.get('failed') or []))}
                    if result.get('uncertain'):
                        receipt['summary'] += '\n⚠️ نتیجه نامشخص؛ قبل از تلاش دوباره پنل را بررسی کنید / Uncertain outcome; inspect panel before retrying.'
                    self.remember(update_key, receipt)
                    return self.bulk_answer(row, receipt)
            # Bounded cache contains no child password and prevents repeated mutations.
            self.remember(update_key, answer)
            return answer
        if text.startswith('/'):
            self.clear_wizard(key)
        return self._legacy_command(row, update)

    def _legacy_command(self, row, update):
        message = self.private_message(row, update)
        if message is None:
            return None
        if not self.account(row) or not self.current(row):
            return ('text', 'پنل شما غیرفعال است؛ با مدیر تماس بگیرید. / Panel access is paused.')
        callback = update.get('callback_query') or {}
        text = str(message.get('text') or '').strip()
        prompt_key = (row['reseller_id'], row['revision'])
        with self.prompt_lock:
            now = time.monotonic()
            for key, prompt in list(self.prompts.items()):
                if prompt[2] <= now or (key[0] == row['reseller_id'] and key != prompt_key):
                    self.prompts.pop(key, None)
            if callback or text.startswith('/'):
                self.prompts.pop(prompt_key, None)
        if callback:
            value = callback.get('data') or ''
            if not isinstance(value,str):
                return None
            native_action = re.fullmatch(r'peer:(bundle|edit|view):([1-9][0-9]{0,12})', value)
            if native_action:
                peer_id=int(native_action[2])
                if native_action[1]=='bundle':
                    return self.bundle(row,peer_id)
                if native_action[1]=='view':
                    if not self.peer_exists(row,peer_id):
                        return self.screen('این مشتری در دسترس نیست.')
                    rows=self.peer_keyboard(peer_id)['inline_keyboard']
                    rows.append([{'text':'⬅️ مشتری‌ها','callback_data':'peers:menu'}])
                    return self.screen('◇ مشتری #'+str(peer_id),rows)
                value = 'manage:' + native_action[2]
            if value == 'peers:menu':
                text = '/peers'
            elif value == 'credit':
                text = '/credit'
            elif re.fullmatch(r'page:[0-9]{1,6}', value):
                text = '/peers ' + value.split(':')[1]
            else:
                matched = re.fullmatch(r'(config|qr|link|manage|rename|renew):([1-9][0-9]{0,12})', value)
                if not matched:
                    return ('text', '/help')
                action, peer_id = matched[1], int(matched[2])
                if action in {'manage','rename','renew'} and not self.peer_exists(row, peer_id):
                    return ('text', 'مشتری در دسترس نیست. / Peer unavailable.')
                if action == 'manage':
                    return ('messages', [{'text': 'نام یا تمدید / Name or renewal', 'reply_markup': {
                        'inline_keyboard': [[{'text': 'تغییر نام / Rename', 'callback_data': 'rename:' + str(peer_id)},
                                             {'text': 'تمدید / Renew', 'callback_data': 'renew:' + str(peer_id)}],
                                            [{'text': '← Back', 'callback_data': 'peer:bundle:' + str(peer_id)}]]}}])
                if action in {'rename', 'renew'}:
                    with self.prompt_lock:
                        self.prompts[prompt_key] = (action, peer_id, time.monotonic() + 300)
                    return ('text', 'نام جدید را بفرستید؛ لغو: /cancel' if action == 'rename' else
                            'روز و حجم را بفرستید: days | GB — لغو: /cancel')
                text = '/' + action + ' ' + str(peer_id)
        elif text == '/cancel':
            with self.prompt_lock:
                self.prompts.pop(prompt_key, None)
            return ('text', 'لغو شد / Cancelled')
        elif not text.startswith('/'):
            with self.prompt_lock:
                prompt = self.prompts.pop(prompt_key, None)
            if prompt and prompt[2] > time.monotonic():
                text = '/' + prompt[0] + ' ' + str(prompt[1]) + ' | ' + text
            else:
                text = '/help'
        head, _, argument = text.partition(' ')
        command = head.split('@', 1)[0].lower()
        operation = 'telegram-update-' + str(row['bot_id']) + '-' + str(update['update_id'])
        if command in {'/start', '/help'}:
            return self.dashboard(row)
        if command == '/credit':
            code, result, _ = self.dispatch(row, 'GET', '/reseller/api/credit')
            if code == 200 and isinstance(result, dict):
                value = result.get('credit') or {}
                seconds = int(value.get('remaining_seconds', 0))
                return self.screen('اعتبار: ' + str(seconds // 86400) + ' روز، ' + str(seconds % 86400 // 3600) +
                        ' ساعت\nPeer باقی‌مانده: ' + str(value.get('remaining_peers', 0)) +
                        ' / ' + str(value.get('max_peers', 0)))
        elif command == '/new':
            parts = [part.strip() for part in argument.split('|')]
            if len(parts) != 3 or not re.fullmatch(r'[0-9]{1,3}', parts[1]) or not re.fullmatch(r'[0-9]{1,6}', parts[2]):
                return ('text', '/new name | days | GB')
            code, result, _ = self.dispatch(row, 'POST', '/reseller/api/peers',
                payload={'name': parts[0], 'days': int(parts[1]), 'volume_gb': int(parts[2])}, operation=operation)
            if code in {200, 201} and result and result.get('id'):
                return self.bundle(row, result['id'])
        elif command == '/peers':
            code, result, _ = self.dispatch(row, 'GET', '/reseller/api/peers')
            if code == 200 and isinstance(result, dict):
                peers = result.get('peers', [])
                page = min(int(argument),max(0,(len(peers)-1)//10)) if re.fullmatch(r'[0-9]{1,6}', argument) else 0
                start = page * 10
                rows=[[{'text':f'{index}. {str(peer.get("name") or "Peer")[:36]}',
                        'callback_data':'peer:view:'+str(peer['id'])}]
                      for index,peer in enumerate(peers[start:start+10],start+1)]
                pages=[]
                if page:
                    pages.append({'text':'صفحهٔ قبل','callback_data':'page:'+str(page-1)})
                if start+10<len(peers):
                    pages.append({'text':'صفحهٔ بعد','callback_data':'page:'+str(page+1)})
                if pages:
                    rows.append(pages)
                blocked=sum(peer.get('status')=='blocked' or peer.get('panel_status')=='blocked' for peer in peers)
                online=sum(peer.get('conn_status')=='online' and peer.get('status')!='blocked'
                           and peer.get('panel_status')!='blocked' for peer in peers)
                return self.screen(f'◇ مشتری‌ها و کانفیگ‌ها · {len(peers)}\n'
                                   f'آنلاین: {online} · آفلاین: {len(peers)-online-blocked} · مسدود: {blocked}',rows)
        elif command in {'/config', '/link', '/qr'} and re.fullmatch(r'[1-9][0-9]{0,12}', argument):
            path = '/reseller/api/peers/' + argument + {'/config': '/config', '/link': '/user-link', '/qr': '/qr'}[command]
            code, result, body = self.dispatch(row, 'GET', path)
            if code == 200:
                if command in {'/config', '/qr'}:
                    return ('document' if command == '/config' else 'photo', body)
                if isinstance(result, dict) and isinstance(result.get('url'), str):
                    return ('text', result['url'])
        elif command in {'/rename', '/renew'}:
            parts = [part.strip() for part in argument.split('|')]
            if not parts or not re.fullmatch(r'[1-9][0-9]{0,12}', parts[0]):
                return ('text', '/help')
            if command == '/rename' and len(parts) == 2:
                payload, action = {'name': parts[1]}, 'edit'
            elif command == '/renew' and len(parts) == 3 and all(re.fullmatch(r'[0-9]{1,6}', p) for p in parts[1:]):
                payload, action = {'days': int(parts[1]), 'volume_gb': int(parts[2])}, 'renew'
            else:
                return ('text', '/help')
            code, result, _ = self.dispatch(row, 'POST', '/reseller/api/peers/' + parts[0] + '/' + action,
                                           payload=payload, operation=operation)
            if code == 200:
                return ('text', 'انجام شد / Done')
        else:
            return ('text', '/help')
        return ('text', 'عملیات انجام نشد؛ مشخصات، اعتبار و وضعیت درخواست را در پنل بررسی کنید. / '
                'Not completed. Check the request and your panel access before retrying.')

    @staticmethod
    def error_status(error):
        value = getattr(error, 'code', '')
        return value if value in {'telegram_invalid_token', 'telegram_conflict', 'telegram_rate_limited',
                                 'telegram_connection_failed', 'telegram_unavailable'} else 'connection_error'

    def send_answer(self, row, token, answer, update=None):
        kind, value = answer
        if kind == 'delivery':
            for item in value:
                if not self.current(row) or not self.account(row):
                    return
                payload = dict(item)
                method = payload.pop('method')
                files = {key: payload.pop(key) for key in ('document', 'photo') if key in payload}
                telegram_data = {'chat_id': row['owner_id'], **payload}
                try:
                    self.transport().call(token, method, telegram_data, **files)
                except BotError as error:
                    if method != 'sendPhoto' or error.code != 'telegram_bad_request':
                        raise
                    # Telegram rejects some valid QR images as photos. Only a
                    # definite 400 permits a document retry of the same bytes.
                    self.transport().call(token, 'sendDocument',
                        {**telegram_data, 'filename': telegram_data.get('filename') or 'wireguard-qr.png'}, document=files['photo'])
            return
        if kind == 'document':
            self.transport().call(token, 'sendDocument', {'chat_id': row['owner_id']}, document=value)
        elif kind == 'photo':
            try:
                self.transport().call(token, 'sendPhoto', {'chat_id': row['owner_id']}, photo=value)
            except BotError as error:
                if error.code != 'telegram_bad_request':
                    raise
                self.transport().call(token, 'sendDocument', {'chat_id': row['owner_id'], 'filename': 'wireguard-qr.png'}, document=value)
        else:
            items=value if kind=='messages' else [{'text':value}]
            message_id=reseller_menu_target(row,update,items)
            for item in items:
                if not self.current(row) or not self.account(row):
                    break
                data={'chat_id':row['owner_id'],'link_preview_options':{'is_disabled':True},**item}
                if message_id is not None:
                    try:
                        self.transport().call(token,'editMessageText',{**data,'message_id':message_id})
                        return
                    except BotError as error:
                        if error.code!='telegram_message_uneditable':
                            raise
                        if not self.current(row) or not self.account(row):
                            return
                self.transport().call(token,'sendMessage',data)

    def poll(self, row, stop):
        try:
            token = self.store.cipher().decrypt(row['token_enc'].encode()).decode()
        except Exception:
            self.store.progress(row, status='credential_error')
            return
        while not stop.is_set() and self.current(row):
            try:
                fresh = self.current(row)
                if not fresh:
                    return
                if not self.account(row):
                    self.store.progress(row, status='panel_paused')
                    stop.wait(5)
                    continue
                updates = self.transport().call(token, 'getUpdates', {'offset': fresh['offset'],
                    'timeout': 25, 'limit': 20, 'allowed_updates': '["message","callback_query"]'})
                if not isinstance(updates, list):
                    raise BotError('telegram_response_invalid')
                self.store.progress(row, status='running')
                for update in updates:
                    if stop.is_set() or not self.current(row):
                        return
                    if not isinstance(update, dict) or type(update.get('update_id')) is not int:
                        continue
                    if update['update_id'] < fresh['offset']:
                        continue
                    callback_id = self.callback_id(row, update)
                    if callback_id:
                        try:
                            self.transport().call(token,'answerCallbackQuery',{'callback_query_id':callback_id},timeout=(2,2))
                        except BotError:
                            pass  # An expired spinner must not replay paid operations.
                    answer = self.command(row, update)
                    # Create/renew already have durable idempotency at this point.
                    # Commit the offset before Telegram delivery, which must not
                    # cause the same paid operation to execute again on failure.
                    self.store.progress(row, offset=update['update_id'] + 1)
                    if answer and self.current(row) and self.account(row):
                        self.send_answer(row,token,answer,update)
            except Exception as error:
                self.store.progress(row, status=self.error_status(error))
                stop.wait(max(10, getattr(error, 'retry_after', 0)))

    def supervise(self):
        import fcntl
        lock_path = self.store.path.with_suffix('.polling.lock')
        lock_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        while True:
            try:
                with open(lock_path, 'a+b') as lock:
                    os.chmod(lock_path, 0o600)
                    try:
                        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        time.sleep(10)
                        continue
                    self.run_leader()
            except Exception:
                time.sleep(10)

    def run_leader(self):
        import asyncio
        from portal_bot_runtime import AsyncBotRuntime
        asyncio.run(AsyncBotRuntime(self).run())

    def ensure_started(self):
        if self.app.testing or not sys.platform.startswith('linux') or self.app.config.get('RESELLER_BOTS_DISABLED'):
            return
        with self.start_lock:
            if not self.started:
                self.started = True
                threading.Thread(target=self.supervise, daemon=True, name='reseller-bots-supervisor').start()


def install_reseller_bot(app, csrf, database):
    if 'reseller_bot' in app.blueprints:
        return
    manager = BotManager(app, database)
    app.extensions['reseller_bots'] = manager
    bp = Blueprint('reseller_bot', __name__)

    @bp.errorhandler(400)
    def security_failure(_error):
        # Flask-WTF may reject before the view. Keep its protection and return
        # a usable error without reflecting token-bearing input or internals.
        return jsonify(error='bot_csrf_rejected',
                       message='نشست امنیتی معتبر نیست؛ صفحه را تازه کنید و دوباره تلاش کنید.'), 400

    @bp.route('/reseller/api/bot', methods=['GET', 'POST', 'DELETE'])
    def settings():
        request.max_content_length = 4096
        identity = session.get('reseller_identity') or {}
        account = manager.accounts.get(identity.get('id', 0)) if isinstance(identity, dict) else None
        if session.get('assumed_owner') is not None:
            guard = app.extensions.get('portal_reseller_identity_guard')
            # Administrative viewing sessions require the native owner cookie
            # on every separate bot-settings request as well as reseller APIs.
            account = guard() if callable(guard) else None
        if not account or account['auth_version'] != identity.get('version'):
            return jsonify(error='login_required'), 401
        if not account['active']:
            return jsonify(error='panel_paused'), 403
        if request.method != 'GET':
            expected = session.get('reseller_csrf') or ''
            supplied = request.headers.get('X-Reseller-CSRF') or ''
            origin = urlsplit(request.headers.get('Origin') or '')
            if (not expected or not supplied or not hmac.compare_digest(expected, supplied) or
                    origin.scheme != request.scheme or origin.netloc.lower() != request.host.lower()):
                return jsonify(error='invalid_csrf'), 403
        if request.method == 'DELETE':
            manager.store.disable(account['id'])
        elif request.method == 'POST':
            if request.content_length and request.content_length > 4096:
                return jsonify(error='invalid_request'), 413
            value = request.get_json(silent=True)
            if not isinstance(value, dict) or set(value) != {'owner_id', 'token'}:
                return jsonify(error='invalid_bot_settings'), 400
            raw_owner = value['owner_id']
            if isinstance(raw_owner, bool) or not re.fullmatch(r'[1-9][0-9]{0,15}', str(raw_owner)):
                return jsonify(error='invalid_owner_id'), 400
            token = value['token']
            if not isinstance(token, str) or not re.fullmatch(r'[1-9][0-9]{4,15}:[A-Za-z0-9_-]{20,120}', token):
                return jsonify(error='invalid_bot_token'), 400
            native_module = sys.modules.get(app.import_name)
            native_loader = getattr(native_module, '_load_tg_settings', None)
            try:
                native = native_loader() if native_loader else {}
                native_tokens = [native.get('bot_token', ''), os.environ.get('TG_BOT_TOKEN', ''),
                                 os.environ.get('TELEGRAM_BOT_TOKEN', '')]
                if any(item and token.split(':')[0] == str(item).split(':')[0] for item in native_tokens):
                    return jsonify(error='native_bot_conflict'), 409
                info = manager.transport().call(token, 'getMe')
                if (not isinstance(info, dict) or type(info.get('id')) is not int or not info.get('is_bot') or
                        not re.fullmatch(r'[A-Za-z0-9_]{5,64}', str(info.get('username') or '')) or
                        str(info['id']) != token.split(':')[0]):
                    raise BotError('invalid_bot_token')
                webhook = manager.transport().call(token, 'getWebhookInfo')
                if not isinstance(webhook, dict) or webhook.get('url'):
                    return jsonify(error='bot_webhook_in_use'), 409
                base_url = app.config.get('RESELLER_BOT_PUBLIC_URL') or request.host_url
                parsed = urlsplit(base_url)
                if (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or
                        parsed.password or parsed.query or parsed.fragment or parsed.path not in {'', '/'}):
                    raise BotError('invalid_panel_url')
                manager.store.save(account['id'], int(raw_owner), token, info, base_url.rstrip('/'))
            except BotError as error:
                code = 429 if error.code == 'telegram_rate_limited' else 409 if error.code in {
                    'telegram_conflict', 'bot_already_assigned'} else 503 if error.code in {
                    'telegram_connection_failed', 'telegram_unavailable'} else 400
                return jsonify(error=error.code, retry_after=error.retry_after), code
            except Exception:
                return jsonify(error='bot_configuration_failed'), 503
        manager.ensure_started()
        factory = app.config.get('RESELLER_BOT_CSRF_FACTORY') if app.testing else None
        if not callable(factory):
            from flask_wtf.csrf import generate_csrf
            factory = generate_csrf
        return jsonify(bot=manager.store.public(manager.store.get(account['id'])), native_csrf=factory())

    @bp.after_request
    def private_response(response):
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response

    @app.after_request
    def start_bot_supervisor(response):
        manager.ensure_started()
        return response

    app.register_blueprint(bp)
