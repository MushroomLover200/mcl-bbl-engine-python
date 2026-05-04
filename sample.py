import sys
from mcl_bbl_engine import Engine

def test():
    if len(sys.argv) < 3:
        print("Usage: python sample.py <username> <password>")
        return

    bbl = Engine.create(
        username=sys.argv[1],
        password=sys.argv[2]
    )

    print(bbl._get_current_term())
    
    def on_log(data):
        print(data)
    
    bbl.on('log', on_log)

    courses = bbl.get_courses()
    for course in courses:
        print(f"Course: {course['courseName']} ({course['id']})")
        print(bbl.get_course_contents(course['id'], as_tree_string=True))

    bbl.close()

if __name__ == "__main__":
    test()
