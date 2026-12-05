from title_level.m import title_level
def _t(t):
    try: return title_level(t)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_levels(observe):
    for t in ("Senior Architect", "Sr. Engineer", "Engineer III", "Engineer II", "Engineer I", "Software Engineer", "Tech Lead", "Misleading Title", "VP of Engineering",
              "Intern", "Junior Dev", "Staff Engineer", "Head of Platform", "L3 Support", "Level 2 Analyst", "Associate", "", "Lead", "Team Lead Senior", "Chief of Staff",
              "IT Technician", "Tier 3", "SENIOR ENGINEER", "Principal", "Mid-Level Dev", "Graduate Engineer", "Leader of Teams", "Senior Lead Developer", None, 5):
        observe(repr(t), _t(t))
