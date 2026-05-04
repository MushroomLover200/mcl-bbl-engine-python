# MCL BBL Engine (Python Port)
A Python package for automating and scraping Malayan Colleges Laguna's Blackboard Learning Management System.

This is a direct port of the original Node.js `mcl-bbl-engine`.

Also... fully AI generated (ported from the original nodejs version)... basically.... slop....

## Prerequisites
* Python 3.7+

## Installation
It is recommended to use a virtual environment.

```bash
python3 -m venv venvx
source venv/bin/activate
pip install .
```

## Sample Usage
```python
from mcl_bbl_engine import Engine

# Initialize an engine object
bbl = Engine.create(
    username='2025180071',
    password='SomePassword'
)

# Fetch courses
courses = bbl.get_courses()

# Fetch calendar events
# get_calendar(days_from_now, days_to_now)
calendar_events = bbl.get_calendar(14, 7)

# Fetches announcements from ALL courses in the current term
announcements = bbl.get_announcements()

# Building a content tree for a course
tree = bbl.get_course_contents(courses[0]['id'], as_tree_string=True)
print(tree)

bbl.close()
```

## Notes
* The engine automatically hides courses from previous terms based on Asia/Manila time.
* **Term Boundaries**:
    * 1st Term (1T): August 18 to November 28
    * 2nd Term (2T): November 29 to April 19
    * 3rd Term (3T): April 20 onwards
