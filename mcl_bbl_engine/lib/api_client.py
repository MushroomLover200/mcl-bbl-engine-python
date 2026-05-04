import requests
import time
from ..utils.index import parse_courses

BASE_URL = 'https://mcl.blackboard.com'
API_BASE = f"{BASE_URL}/learn/api/v1"

class APIClient:
    """
    Handles interactions with Blackboard APIs.
    """
    def __init__(self):
        self.cookie = None
        self.user_data = None
        self.xsrf_token = None
        
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36',
            'Origin': BASE_URL,
            'Referer': f"{BASE_URL}/ultra",
            'Accept': 'application/json, text/plain, */*',
            'X-Requested-With': 'XMLHttpRequest'
        })

        self.callbacks = {
            'log': [],
            'error': [],
            'fetch:courses': [],
            'cookie:update': []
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

    def set_session(self, cookie=None, user_data=None, xsrf_token=None):
        if cookie:
            self.cookie = cookie
            # Update session cookies
            for c in cookie.split('; '):
                if '=' in c:
                    k, v = c.split('=', 1)
                    self.session.cookies.set(k, v, domain='mcl.blackboard.com')
                    
        if user_data:
            self.user_data = user_data
        if xsrf_token:
            self.xsrf_token = xsrf_token

    def get_courses(self):
        """
        Fetches the user's courses.
        """
        if not self.user_data:
            raise Exception("Cannot fetch courses: User data not available.")
            
        self._log('INFO', 'Fetching courses via API.')
        
        url = f"{API_BASE}/users/{self.user_data['id']}/memberships?expand=course.effectiveAvailability,course.permissions,courseRole&includeCount=true&limit=10000"

        response = self._fetch_with_bbl_cookies(url)
        parsed = parse_courses(response.json())
        courses = parsed['courses']
        
        self.emit('fetch:courses', courses)
        self._log('INFO', 'Successfully fetched and processed courses.')
        return courses

    def _fetch_with_bbl_cookies(self, url, method='GET', body=None, headers=None):
        if not self.cookie:
            raise Exception('Cannot fetch: Session cookie is not available.')

        method = method.upper()
        request_headers = headers.copy() if headers else {}
        
        # Cookies are already in self.session.cookies if set_session was called.
        # But for robustness we can ensure they are there.

        if method in ['PUT', 'POST', 'PATCH', 'DELETE']:
            if not self.xsrf_token:
                print(f"ERROR: State-changing request ({method}) made without xsrf_token!")
            else:
                request_headers['X-Blackboard-Xsrf'] = self.xsrf_token

        response = self.session.request(
            method=method,
            url=url,
            json=body,
            headers=request_headers
        )

        # Check for new cookies in response
        if 'Set-Cookie' in response.headers:
            # requests handles this internally, but we might want to emit it
            # for the session manager to stay in sync if it's using a separate session.
            # In our case, Engine coordinates them.
            self.emit('cookie:update', response.headers['Set-Cookie'])

        response.raise_for_status()
        return response
