import time
import datetime
import pytz
import threading
from .lib.session_manager import SessionManager
from .lib.api_client import APIClient
from .utils.index import strip_html_with_formatting

class Engine:
    """
    The Engine class acts as a facade, coordinating browser automation 
    and API interactions.
    """
    @classmethod
    def create(cls, username, password, refresh_interval=900000):
        """
        Initializes the engine and establishes a session.
        """
        engine = cls(username, password, refresh_interval)
        # In Python, we don't have top-level await in constructor,
        # but we can call an initialize method.
        engine._initialize()
        return engine

    def __init__(self, username, password, refresh_interval=900000):
        self.username = username
        self.password = password
        self.refresh_interval = refresh_interval
        
        self.current_term = self._get_current_term()
        self.session = SessionManager(username=username, password=password)
        self.api = APIClient()
        self.is_busy = False
        self.courses = None
        
        self.callbacks = {
            'log': [],
            'error': [],
            'userData:update': [],
            'cookie:update': [],
            'xsrf:update': [],
            'fetch:courses': []
        }

        self._setup_forwarding()

    def on(self, event, callback):
        if event in self.callbacks:
            self.callbacks[event].append(callback)

    def emit(self, event, *args):
        if event in self.callbacks:
            for callback in self.callbacks[event]:
                callback(*args)

    def _initialize(self):
        self.session.initialize()
        self.session.start_session_keep_alive(self.refresh_interval)

    def _get_current_term(self):
        """
        Determines the current academic term and year based on the Asia/Manila timezone.
        """
        manila_tz = pytz.timezone('Asia/Manila')
        now = datetime.datetime.now(manila_tz)
        
        year = now.year
        month = now.month
        day = now.day

        # Academic Year Logic: Starts Aug 18
        ay_start_year = year
        if month < 8 or (month == 8 and day < 18):
            ay_start_year = year - 1
            
        ay_end_year = ay_start_year + 1
        academic_year = f"{str(ay_start_year)[2:4]}.{str(ay_end_year)[2:4]}"

        current_date = datetime.date(year, month, day)
        first_term_start = datetime.date(ay_start_year, 8, 18)
        first_term_end = datetime.date(ay_start_year, 11, 28)
        second_term_start = datetime.date(ay_start_year, 11, 29)
        third_term_start = datetime.date(ay_end_year, 4, 20)

        if first_term_start <= current_date <= first_term_end:
            term = "1T"
        elif second_term_start <= current_date < third_term_start:
            term = "2T"
        else:
            term = "3T"

        return {
            "term": term,
            "academicYear": academic_year,
            "full": f"{term}.{academic_year}"
        }

    def _setup_forwarding(self):
        self._proxy_events(self.session, ['log', 'error', 'userData:update', 'cookie:update', 'xsrf:update'])
        self._proxy_events(self.api, ['log', 'error', 'fetch:courses'])

        self.session.on('cookie:update', lambda cookie: self.api.set_session(cookie=cookie))
        self.session.on('userData:update', lambda user_data: self.api.set_session(user_data=user_data))
        self.session.on('xsrf:update', lambda xsrf_token: self.api.set_session(xsrf_token=xsrf_token))

        self.api.on('cookie:update', lambda set_cookie: self.session.update_cookies(set_cookie))

    def _proxy_events(self, source, events):
        for event in events:
            source.on(event, lambda *args, e=event: self.emit(e, *args))

    def _log(self, level, message):
        self.emit('log', {'date': int(time.time() * 1000), 'level': level, 'message': message})

    def get_courses(self, force_refresh=False):
        """
        Fetches courses list directly. Caches the result after the first fetch.
        """
        if not force_refresh and self.courses:
            return self.courses

        if self.is_busy:
            self._log('WARN', 'Engine is busy. Operation cancelled.')
            return False

        self.is_busy = True
        try:
            fetched_courses = self.api.get_courses()
            term_full = self._get_current_term()['full']
            self.courses = [c for c in fetched_courses if term_full in c.get('originalId', '')]
            return self.courses
        finally:
            self.is_busy = False

    def get_course_sections(self, course_id):
        """
        Fetch the root sections/lessons of a course.
        """
        url = f"https://mcl.blackboard.com/learn/api/v1/courses/{course_id}/contents/ROOT/children?limit=50"
        response = self.api._fetch_with_bbl_cookies(url)
        results = response.json().get('results', [])
        return [val for val in results if val.get('contentHandler') in ['resource/x-bb-lesson', 'resource/x-bb-folder']]

    def get_course_object_children(self, course_id, item_id):
        """
        Fetches the children of a specific course item (like a folder or module).
        """
        url = f"https://mcl.blackboard.com/learn/api/v1/courses/{course_id}/contents/{item_id}/children?@view=Summary&limit=50"
        response = self.api._fetch_with_bbl_cookies(url)
        return response.json().get('results', [])

    def get_course_contents(self, course_id, as_tree_string=False):
        """
        Recursively fetches course contents to build a JSON tree.
        """
        self._log('INFO', f"Building content tree for course {course_id}")
        sections = self.get_course_sections(course_id)

        # Filter out unwanted sections
        filtered_sections = []
        for item in sections:
            title = item.get('title', '')
            if any(x in title for x in ['Technical Support', 'Module 0', 'Ask LEIA', 'Academic and Student Support Services and Resources']):
                continue
            filtered_sections.append(item)

        def resolve_children(items):
            for item in items:
                if item.get('contentHandler') in ['resource/x-bb-lesson', 'resource/x-bb-folder']:
                    item['children'] = self.get_course_object_children(course_id, item['id'])
                    resolve_children(item['children'])

        resolve_children(filtered_sections)

        if as_tree_string:
            courses = self.get_courses()
            course = next((c for c in courses if c['id'] == course_id), None)
            course_title = course['courseName'] if course else course_id
            return self._build_tree_string(course_title, filtered_sections)

        return filtered_sections

    def _build_tree_string(self, root_title, items, prefix=''):
        result = ''
        if prefix == '':
            result += f"{root_title}\n"

        for i, item in enumerate(items):
            is_last = i == len(items) - 1
            pointer = '└── ' if is_last else '├── '
            
            title = item.get('title', 'Untitled')
            handler = f" ({item['contentHandler']})" if item.get('contentHandler') else ''
            result += f"{prefix}{pointer}{title}{handler}\n"
            
            children = item.get('children', [])
            if children:
                child_prefix = prefix + ('    ' if is_last else '│   ')
                result += self._build_tree_string(None, children, child_prefix)
        return result

    def get_announcements(self, unread_only=True, course_id=''):
        """
        Fetches announcements.
        """
        if course_id:
            self._log('INFO', f"Fetching announcements for course {course_id}")
            url = f"https://mcl.blackboard.com/learn/api/v1/courses/{course_id}/announcements?limit=10&offset=0&sort=startDateRestriction%28desc%29"
            response = self.api._fetch_with_bbl_cookies(url)
            results = response.json().get('results', [])
            if unread_only:
                results = [r for r in results if r.get('readStatus', {}).get('isRead') is False]
            return results

        self._log('INFO', 'No course_id provided. Fetching announcements for all current term courses.')
        current_courses = self.get_courses()

        if not current_courses:
            self._log('WARN', 'No courses found for the current term.')
            return []

        all_announcements = []
        for course in current_courses:
            try:
                url = f"https://mcl.blackboard.com/learn/api/v1/courses/{course['id']}/announcements?limit=10&offset=0&sort=startDateRestriction%28desc%29"
                response = self.api._fetch_with_bbl_cookies(url)
                results = response.json().get('results', [])
                for ann in results:
                    ann['courseCode'] = course['courseCode']
                    ann['courseName'] = course['courseName']
                    all_announcements.append(ann)
            except Exception as err:
                self._log('ERROR', f"Failed to fetch announcements for {course['courseCode']}: {str(err)}")

        # Sort by date descending
        all_announcements.sort(key=lambda x: x.get('created', x.get('startDateRestriction', '')), reverse=True)

        if unread_only:
            all_announcements = [r for r in all_announcements if r.get('readStatus', {}).get('isRead') is False]

        return all_announcements

    def _set_announcement_view_status(self, read_status, course_id='', announcement_id=''):
        if not course_id or not announcement_id:
            return False

        try:
            url = f"https://mcl.blackboard.com/learn/api/v1/courses/{course_id}/announcements/{announcement_id}/status"
            response = self.api._fetch_with_bbl_cookies(
                url,
                method='PUT',
                body={'isRead': read_status}
            )
            return 200 <= response.status_code < 300
        except Exception as err:
            self._log('ERROR', f"Failed to set announcement status: {str(err)}")
            return False

    def read_announcement(self, course_id='', announcement_id=''):
        return self._set_announcement_view_status(True, course_id, announcement_id)

    def unread_announcement(self, course_id='', announcement_id=''):
        return self._set_announcement_view_status(False, course_id, announcement_id)

    def get_calendar(self, days_from_now, days_to_now=0):
        """
        Fetches calendar events within a specific time range.
        """
        self._log('INFO', f"Fetching calendar from {days_to_now} days ago to {days_from_now} days ahead")

        now = datetime.datetime.now(datetime.timezone.utc)
        since_date = now - datetime.timedelta(days=days_to_now)
        until_date = now + datetime.timedelta(days=days_from_now)

        since = since_date.isoformat().replace('+00:00', 'Z')
        until = until_date.isoformat().replace('+00:00', 'Z')

        url = f"https://mcl.blackboard.com/learn/api/v1/calendars/calendarItems?since={since}&until={until}"
        response = self.api._fetch_with_bbl_cookies(url)
        calendar = response.json()

        return calendar.get('results', calendar)

    def get_grades(self, course_id='', activity_id=''):
        """
        Fetches grades for a specific course and activity.
        """
        if not course_id or not activity_id:
            return None

        try:
            url = f"https://mcl.blackboard.com/learn/api/v1/courses/{course_id}/gradebook/columns/{activity_id}/grades"
            response = self.api._fetch_with_bbl_cookies(url)
            return response.json()
        except requests.exceptions.HTTPError as err:
            if err.response.status_code == 404:
                return None
            self._log('ERROR', f"Failed to fetch grades for course {course_id}, activity {activity_id}: {str(err)}")
            return None
        except Exception as err:
            self._log('ERROR', f"Failed to fetch grades for course {course_id}, activity {activity_id}: {str(err)}")
            return None

    def get_pending_activities(self, days_ahead=30):
        """
        Fetches activities that are currently active and have no submission/attempts.
        """
        self._log('INFO', f"Fetching pending activities for the next {days_ahead} days.")

        now = datetime.datetime.now(datetime.timezone.utc)
        events = self.get_calendar(days_ahead, 0)

        potential_activities = []
        for event in events:
            if event.get('itemSourceType') != 'blackboard.platform.gradebook2.GradableItem':
                continue

            # Parse ISO dates. Python 3.7+ can handle 'Z' with fromisoformat after some tweaks
            # or we can use a more robust parser. For simplicity:
            def parse_date(date_str):
                return datetime.datetime.fromisoformat(date_str.replace('Z', '+00:00'))

            start = parse_date(event['startDate'])
            end = parse_date(event['endDate'])

            if start == end:
                if now <= end:
                    potential_activities.append(event)
            elif start <= now <= end:
                potential_activities.append(event)

        pending = []
        for activity in potential_activities:
            course_id = activity['calendarId']
            activity_id = activity['itemSourceId']

            grade_info = self.get_grades(course_id, activity_id)

            if grade_info and grade_info.get('permissions', {}).get('createAttempt') is False:
                continue

            has_attempts = grade_info and \
                           grade_info.get('results') and \
                           len(grade_info['results']) > 0 and \
                           grade_info['results'][0].get('lastAttemptId') is not None

            if not has_attempts:
                pending.append({
                    'title': activity['title'],
                    'courseId': course_id,
                    'activityId': activity_id,
                    'startDate': activity['startDate'],
                    'endDate': activity['endDate'],
                    'type': activity.get('dynamicCalendarItemProps', {}).get('eventType'),
                    'calendarName': activity.get('calendarNameLocalizable', {}).get('rawValue')
                })

        return pending

    def close(self):
        self._log('INFO', 'Closing Engine.')
        self.session.close()
