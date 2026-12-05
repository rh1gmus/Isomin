from norm_title.m import norm_title
def _t(n):
    try: return norm_title(n)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_title(observe):
    for n in ("Senior Software Engineer (m/f/d)", "Remote - Sr. DevOps", "Hybrid Jr Analyst", "C++ Developer", "  Lead  ", "Engineer (x)", "DevOps/SRE", "", "(m/f/w/d)",
              "Data Engineer (Remote)", "Sr", "Junior", "\u00dcn\u00efcode Dev", "a\u00a0b", "A\tB", "tab\u2003em", "Sr. Remote", "SENIOR dev", "dev  (  )", "(m)", None, 5):
        observe(repr(n), _t(n))
