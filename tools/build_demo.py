"""Build the online demo docs/demo.html from the real interface web/index.html
(wired to the sample data in docs/mock.js).

Re-run after changing the interface:  python tools/build_demo.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/James18000/tg-digest"

BANNER = (
    '<div style="background:linear-gradient(90deg,#3b6cf6,#7a5cf6);color:#fff;text-align:center;'
    'padding:9px 16px;font-size:14px">🧪 Online demo · sample data, every button works. Try "Run now" · '
    '<a href="./" style="color:#fff;font-weight:600">Back to overview</a> · '
    f'<a href="{REPO}" style="color:#fff;font-weight:600">Source code →</a></div>\n'
)

src = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
for marker in ("<body>\n", "<script>\nconst $", "<title>TG Digest</title>"):
    assert marker in src, f"marker not found: {marker!r}"
out = (src.replace("<title>TG Digest</title>", "<title>TG Digest · Online demo</title>", 1)
          .replace("<body>\n", "<body>\n" + BANNER, 1)
          .replace("<script>\nconst $", '<script src="mock.js"></script>\n<script>\nconst $', 1))
(ROOT / "docs" / "demo.html").write_text(out, encoding="utf-8")
print("Built docs/demo.html")
