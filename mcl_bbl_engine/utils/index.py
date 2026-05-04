import re

def get_string(string, left, right):
    """
    Extracts a substring between two delimiters.
    """
    if not string or not isinstance(string, str):
        return None
    try:
        start = string.index(left) + len(left)
        end = string.index(right, start)
        return string[start:end]
    except ValueError:
        return None

def parse_courses(courses_data_object):
    """
    Processes a raw LMS course enrollment object.
    """
    if not courses_data_object or "results" not in courses_data_object or not isinstance(courses_data_object["results"], list):
        return {"courses": []}
    
    courses = []
    for enrollment in courses_data_object["results"]:
        course_details = enrollment.get("course")
        if course_details and not course_details.get("isOrganization"):
            details = parse_course_details(course_details.get("courseId"))
            details["courseName"] = course_details.get("name")
            details["id"] = course_details.get("id")
            courses.append(details)
            
    return {"courses": courses}

def parse_course_details(course_id):
    """
    Parses courseId to extract course code, term, and school year.
    """
    if not course_id:
        return {
            "originalId": "N/A",
            "courseCode": "N/A",
            "term": "N/A",
            "schoolYear": "N/A"
        }
        
    parts = course_id.split('.')
    
    # 1. Actual Course ID is usually the first segment
    course_code = parts[0]

    # 2. Extract Term using Regex (Looking for patterns like 1T, 2T, 3T)
    term_match = re.search(r'(\d+T)', course_id)
    term = term_match.group(1) if term_match else "N/A"

    # 3. Extract School Year using Regex (Looking for YY.YY pattern)
    year_match = re.search(r'(\d{2})\.(\d{2})', course_id)
    school_year = f"{year_match.group(1)}.{year_match.group(2)}" if year_match else "N/A"

    return {
        "originalId": course_id,
        "courseCode": course_code,
        "term": term,
        "schoolYear": school_year
    }

def strip_html_with_formatting(html, indent_str=' '):
    """
    Strips HTML tags but preserves layout for paragraphs and line breaks.
    """
    if not html:
        return ""

    text = html

    # 1. Remove script and style tags entirely
    text = re.sub(r'<(script|style)[^>]*>[\s\S]*?</\1>', '', text, flags=re.IGNORECASE)

    # 2. Handle <br> tags (replace with a newline)
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)

    # 3. Handle <p> tags
    # Replace opening <p> with a newline + indent
    text = re.sub(r'<p[^>]*>', f'\n{indent_str}', text, flags=re.IGNORECASE)
    # Replace closing </p> with a newline
    text = re.sub(r'</p>', '\n', text, flags=re.IGNORECASE)

    # 4. Handle <div> tags (often used for blocks)
    text = re.sub(r'<div[^>]*>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</div>', '\n', text, flags=re.IGNORECASE)

    # 5. Remove all remaining HTML tags
    text = re.sub(r'<[^>]*>', '', text)

    # 6. Decode HTML Entities
    entities = {
        '&nbsp;': ' ',
        '&amp;': '&',
        '&lt;': '<',
        '&gt;': '>',
        '&quot;': '"',
        '&apos;': "'",
        '&copy;': '©'
    }
    def replace_entity(match):
        entity = match.group(0)
        return entities.get(entity, entity)
    
    text = re.sub(r'&[a-z0-9]+;', replace_entity, text, flags=re.IGNORECASE)
    
    text = re.sub(r'\n\s*\n\s*\n', '\n\n', text)
    return text.strip()
