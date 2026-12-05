from strip_html.m import strip_html
def test_strip(observe):
    for t in (None, "", "   ", "<p>Hi</p>", "a<br>b", "<b>bold</b> and <i>it</i>", "x<script>\nvar a = 1;\n</script>y",
              "x<SCRIPT>alert(1)</Script>y", "<style>\n.a{}\n</style>text", "&lt;b&gt;x&lt;/b&gt; &amp; y", "&amp;lt;tag&amp;gt;",
              "<div", "a < b > c", "line1\n\n\tline2", "<script>a</script><script>b</script>z", "<p class='x'>t</p>", "&nbsp;a&nbsp;", "&#60;i&#62;q"):
        observe(repr(t), strip_html(t))
