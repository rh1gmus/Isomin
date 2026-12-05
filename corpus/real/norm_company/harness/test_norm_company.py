from norm_company.m import norm_company
def _t(n):
    try: return norm_company(n)
    except Exception as e: return ("raised", type(e).__name__, str(e))
def test_company(observe):
    for n in ("Acme Inc.", "ACME, LLC", "The Acme Company", "Cooper & Sons Co.", "AT&T Inc", "  spaced   out  ", "Corporation of the Co", "Ltd", "", "inc", "-Dash-",
              "Acme GmbH.", "Co-op", "Smith & Wesson Corp", "Theo Corp", "Mycompany", "a . b", "X,", "...", "Cooper", "Acme\tInc", "ACME CORPORATION", None, 5):
        observe(repr(n), _t(n))
