from pathlib import Path
import math
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.ttfonts import TTFont
import reportlab.pdfbase.pdfmetrics as fm

BASE = Path(__file__).resolve().parent
X = BASE.parent
E = X / "results"
R = X / "docs"
R.mkdir(exist_ok=True, parents=True)
for f, name in dict(
    r="Sans-Regular", m="Sans-Medium", b="Sans-SemiBold", h="Sans-Bold", c="Mono-Medium"
).items():
    fm.registerFont(TTFont(f, str((R / "fonts") / ("IBMPlex" + name + ".ttf"))))
W, H = A4
L = 43
RGT = W - L
M = RGT - L


def width(t, s, f):
    return fm.stringWidth(t, f, s)


class Page:
    def __init__(self, path, title, n, cat):
        self.c = c = canvas.Canvas(
            str(path), pagesize=A4, pageCompression=1, invariant=1, lang="en-US"
        )
        c.setTitle(title)
        c.setAuthor("Ardoise | X288 project")
        c.setSubject("Qwen3 verification, paired GPU energy measurements and calculator-assisted arithmetic")
        self.p = 0
        self.n = n
        self.errors = []
        self.cat = cat
        self.path = path

    def text(self, x, y, t, s=10.6, f="r", w=None, align="l", white=False):
        t = str(t)
        tw = width(t, s, f)
        xx = x - {"l": 0, "r": tw, "m": tw / 2}[align]
        if (w != None and tw > w + 0.2) or xx < 18 or xx + tw > W - 18 or y > H - 16 or y - s < 8:
            self.errors.append((self.p, "extent", round(tw, 1), w, y, t[:53]))
        for ch in t:
            if ord(ch) not in fm.getFont(f).face.charWidths:
                self.errors.append((self.p, "glyph", ch))
        v = (xx, y - 0.74 * s, xx + tw, y + 0.18 * s, t)
        for a, b, d, e, other in self.bounds:
            if min(d, v[2]) - max(a, xx) > 0.3 and min(e, v[3]) - max(b, v[1]) > 0.35:
                self.errors.append((self.p, "collision", other[:34], t[:34]))
        self.bounds.append(v)
        c = self.c
        c.setFillGray(1 if white else 0)
        c.setFont(f, s)
        c.drawString(xx, H - y, t)

    def mid(self, x, y, t, s=10.6, f="r", w=None, white=False):
        self.text(x, y, t, s, f, w, "m", white)

    def end(self, x, y, t, s=10.6, f="r", w=None):
        self.text(x, y, t, s, f, w, "r")

    def box(self, x, y, w, h, fill=None, lw=0.6):
        c = self.c
        c.setLineWidth(lw)
        c.setStrokeGray(0)
        if fill != None:
            c.setFillGray(fill)
        c.rect(x, H - y - h, w, h, stroke=int(lw > 0), fill=int(fill != None))

    def line(self, x, y, x2, y2=None, lw=0.5, dash=None):
        c = self.c
        c.setStrokeGray(0)
        c.setLineWidth(lw)
        c.setDash(dash or [])
        c.line(x, H - y, x2, H - (y if y2 == None else y2))
        c.setDash([])

    def para(self, y, t, x=L, w=M, s=11.2, lead=15.8, f="r", bottom=783):
        out = []
        for block in t.split("\n"):
            line = ""
            for word in block.split():
                v = (line + " " + word).strip()
                if width(v, s, f) > w and line:
                    out.append(line)
                    line = word
                else:
                    line = v
            out.append(line)
        for z in out:
            self.text(x, y, z, s, f, w)
            y += lead
        if y - lead > bottom + 0.1:
            self.errors.append((self.p, "overset", round(y - lead), bottom, t[:42]))
        return y

    def sub(self, y, title, x=L, w=M):
        self.text(x, y, title, 14.7, "b", w)
        self.line(x, y + 8, x + w, lw=0.65)

    def note(self, y, title, txt, x=L, w=M, bottom=775):
        self.text(x, y, title, 12.2, "b", w)
        self.para(y + 19, txt, x, w, 10.8, 14.8, bottom=bottom)

    def arrow(self, x, y, u, v):
        self.line(x, y, u, v, 1.05)
        theta = math.atan2(v - y, u - x)
        for a in [-0.47, 0.47]:
            self.line(u, v, u - 5.3 * math.cos(theta + a), v - 5.3 * math.sin(theta + a), 1.05)

    def node(self, x, y, w, h, title, sub="", black=False):
        self.box(x, y, w, h, 0 if black else 1, 1.05)
        self.mid(x + w / 2, y + h / 2 + (-2.2 if sub else 3.6), title, 10.9, "b", w - 9, black)
        if sub:
            self.mid(x + w / 2, y + h / 2 + 11.1, sub, 9, "r", w - 8, black)

    def top(self, tag, title, under, source, size=28):
        if self.p:
            self.c.showPage()
        self.p += 1
        self.bounds = []
        c = self.c
        dest = "page%d" % self.p
        c.bookmarkPage(dest)
        c.addOutlineEntry(title, dest)
        for k in range(3):
            self.line(L + 1 + 4 * k, 42, L + 7 + 4 * k, 29, 1.9)
        self.text(L + 23, 39, "ARDOISE   /   X288", 10, "h")
        self.end(RGT, 39, self.cat + "     /     v2.2.0", 8.6, "c")
        self.line(L, 52, RGT, lw=1.15)
        self.text(L, 79, tag.upper(), 9.2, "c", M)
        self.text(L, 117, title, size, "h", M)
        self.para(144, under, s=12, lead=16.3, f="m", bottom=178)
        self.line(L, 791, RGT, lw=0.85)
        self.text(L, 809, source, 8.35, "m", 421)
        self.end(RGT, 809, f"{self.p:02d}   /   {self.n:02d}", 8.6, "c")

    def table(self, y, widths, rows, formats=None, ht=26, s=10, header=9.0, emph=(), x=L):
        formats = formats or "l" + "r" * (len(widths) - 1)
        assert abs(sum(widths) - M) < 2 and len(formats) == len(widths)
        w = sum(widths)
        self.line(x, y, x + w, lw=1.15)
        for i, row in enumerate(rows):
            assert len(row) == len(widths), row
            off = x
            for j, (cell, span, align) in enumerate(zip(row, widths, formats)):
                sz = header if not i else s
                ft = "b" if not i or i in emph else ("m" if j == 0 else "r")
                z = {"l": off + 4, "m": off + span / 2, "r": off + span - 4}[align]
                self.text(z, y + ht / 2 + 0.34 * sz, cell, sz, ft, span - 8, align)
                off += span
            y += ht
            self.line(x, y, x + w, lw=0.82 if i == 0 or i == len(rows) - 1 else 0.27)
        return y

    def link(self, x, y, t, url, s=10.2, ww=M):
        self.text(x, y, t, s, "b", ww)
        n = width(t, s, "b")
        self.line(x, y + 2.5, x + n, lw=0.45)
        self.c.linkURL(url, (x, H - y - 4, x + n, H - y + s), relative=0, thickness=0)

    def endpage(self):
        assert self.p == self.n
        self.c.save()
        print(self.path, len(self.errors), self.errors[:30])
        return not self.errors
