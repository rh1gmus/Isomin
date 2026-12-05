from clamav_detections.m import parse_detections
def _t(*a):
    try: return parse_detections(*a)
    except Exception as e: return ("raised", type(e).__name__, str(e))
T = "\n".join(["/scan/a.txt: Win.Test FOUND", "/scan/sub/b.exe: Eicar-Signature FOUND", "/scan: Root.Sig FOUND", "/scan-evil/x: Sib.Sig FOUND",
                "/other/y: Other.Sig FOUND", "WARNING: cannot open /scan/w", "/scan/c d.txt: Space.Sig FOUND", "rel/path: A FOUND", "/scan/z: OK",
                "  /scan/t: Trail.Sig FOUND  ", "/scan/u: Two Words FOUND", "/scan/v: V.Sig FOUND extra", "----------- SCAN SUMMARY -----------", "/scan/late: Late.Sig FOUND"])
def test_detect(observe):
    for root in ("/scan", "/scan/", "/scan/sub", "/nonexistent", "scan", ""):
        observe(f"lf/{root}", _t(T, root)); observe(f"crlf/{root}", _t(T.replace("\n", "\r\n"), root))
    for t in ("", "SCAN SUMMARY", "/scan/a: X FOUND", "/scan/a: X FOUND\n", "\n\n/scan/a: X FOUND\n\n", None, 5):
        observe(repr(t), _t(t, "/scan"))
    observe("noneroot", _t(T, None))
