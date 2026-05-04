import requests
import re
import json
import time
import threading
from urllib.parse import urlencode

BASE_URL = 'https://mcl.blackboard.com'

class SessionManager:
    """
    Handles authentication and session maintenance using Requests.
    """
    def __init__(self, username, password):
        self.username = username
        self.password = password
        self.user_data = None
        self.refresh_interval_thread = None
        self.stop_refresh = threading.Event()
        
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
            'Accept-Language': 'en-US,en;q=0.9',
        })
        
        self.callbacks = {
            'log': [],
            'cookie:update': [],
            'xsrf:update': [],
            'userData:update': []
        }

    def on(self, event, callback):
        if event in self.callbacks:
            self.callbacks[event].append(callback)

    def emit(self, event, *args):
        if event in self.callbacks:
            for callback in self.callbacks[event]:
                callback(*args)

    def _log(self, level, message):
        self.emit('log', {'date': int(time.time() * 1000), 'level': level, 'message': message})

    def _get_cookie_string(self):
        return "; ".join([f"{k}={v}" for k, v in self.session.cookies.items()])

    def _get_xsrf_token(self):
        cookie_str = self._get_cookie_string()
        bb_router_match = re.search(r'BbRouter=([^;]+)', cookie_str)
        if not bb_router_match:
            return None
        
        bb_router_val = bb_router_match.group(1)
        xsrf_match = re.search(r'xsrf:([^,]+)', bb_router_val)
        return xsrf_match.group(1) if xsrf_match else None

    def initialize(self):
        try:
            self._log('INFO', 'SessionManager initialization started (Requests).')

            # 1. Initial GET request to retrieve JSESSIONID and Nonce
            self._log('INFO', 'Sending initial GET request...')
            self.session.cookies.set('COOKIE_CONSENT_ACCEPTED', 'true', domain='mcl.blackboard.com')
            
            response = self.session.get(f"{BASE_URL}/")
            
            # Extract Nonce from HTML
            nonce_match = re.search(r'name="blackboard\.platform\.security\.NonceUtil\.nonce\.ajax" value="([^"]+)"', response.text)
            nonce = nonce_match.group(1) if nonce_match else ''

            if not nonce:
                self._log('WARN', 'Could not find security nonce in login page. Login might fail.')

            # 2. POST request to login
            self._log('INFO', 'Sending POST request to login...')
            
            login_data = {
                'user_id': self.username,
                'password': self.password,
                'login': 'Sign In',
                'action': 'login',
                'new_loc': '',
                'blackboard.platform.security.NonceUtil.nonce.ajax': nonce
            }

            # Requests handles redirects, but JS code disabled it and handled manually.
            # We can let Requests handle it, or disable and check status 302.
            # The JS code checked for 302 and Location header.
            post_response = self.session.post(
                f"{BASE_URL}/webapps/login/",
                data=login_data,
                headers={
                    'Content-Type': 'application/x-www-form-urlencoded',
                    'Origin': BASE_URL,
                    'Referer': f"{BASE_URL}/"
                },
                allow_redirects=False
            )

            # Expected a 302 redirect on successful login
            if post_response.status_code != 302 and 'Location' not in post_response.headers:
                self._log('ERROR', 'Login failed: Expected redirect not found.')
                raise Exception('Authentication failed.')

            self._log('INFO', 'Login successful.')
            
            # 3. Get user data from ultra page
            self._fetch_user_data()
            
            self.emit('cookie:update', self._get_cookie_string())
            self.emit('xsrf:update', self._get_xsrf_token())
            return True
        except Exception as error:
            self._log('ERROR', f"Initialization failed: {str(error)}")
            raise error

    def _fetch_user_data(self):
        self._log('INFO', 'Fetching user data...')
        ultra_response = self.session.get(f"{BASE_URL}/ultra")
        
        # Extract user data JSON object from the page script
        user_data_match = re.search(r'user:\s*(\{.*?\}),\n', ultra_response.text)
        if user_data_match and user_data_match.group(1):
             try:
                 self.user_data = json.loads(user_data_match.group(1))
                 self.emit('userData:update', self.user_data)
                 self._log('INFO', 'User data extracted successfully.')
             except Exception as e:
                 self._log('ERROR', f"Failed to parse userData JSON: {str(e)}")
        else:
             self._log('ERROR', 'Could not find user data in /ultra response.')

    def refresh_cookie(self):
        self._log('INFO', 'Refreshing session via /ultra...')
        try:
            response = self.session.get(f"{BASE_URL}/ultra")
            self.emit('cookie:update', self._get_cookie_string())
            self.emit('xsrf:update', self._get_xsrf_token())
            return self._get_cookie_string()
        except Exception as error:
            self._log('ERROR', f"Failed to refresh cookie: {str(error)}")

    def start_session_keep_alive(self, interval_ms=900000):
        if self.refresh_interval_thread:
            self.stop_refresh.set()
            self.refresh_interval_thread.join()
        
        self.stop_refresh.clear()
        interval_sec = interval_ms / 1000.0
        
        def keep_alive():
            while not self.stop_refresh.wait(interval_sec):
                self._log('DEBUG', 'Performing periodic session refresh.')
                try:
                    self.refresh_cookie()
                except Exception as e:
                    self.emit('error', e)
        
        self.refresh_interval_thread = threading.Thread(target=keep_alive, daemon=True)
        self.refresh_interval_thread.start()

    def update_cookies(self, set_cookie_headers):
        # In Requests, cookies are updated automatically in the session.
        # But if we receive manual set-cookie headers, we might need to parse them.
        if not set_cookie_headers:
            return
        
        if isinstance(set_cookie_headers, str):
            set_cookie_headers = [set_cookie_headers]
            
        for header in set_cookie_headers:
            # Basic parsing of Set-Cookie header
            parts = header.split(';')[0].split('=', 1)
            if len(parts) == 2:
                self.session.cookies.set(parts[0].strip(), parts[1].strip(), domain='mcl.blackboard.com')
        
        self.emit('cookie:update', self._get_cookie_string())
        self.emit('xsrf:update', self._get_xsrf_token())

    def close(self):
        self.stop_refresh.set()
        if self.refresh_interval_thread:
            self.refresh_interval_thread.join()
        self.session.close()
        self._log('INFO', 'Session closed.')
