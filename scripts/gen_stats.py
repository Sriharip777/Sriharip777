"""Render an animated GitHub stats panel (SVG) in the profile card's style.

usage: python scripts/gen_stats.py <username> <out.svg>
Reads public data only: the REST API (set GITHUB_TOKEN for a higher rate limit)
and the public contribution calendar. If anything fails, the old SVG is kept.
"""
import datetime as dt
import base64, json, math, os, re, sys, urllib.request
from xml.sax.saxutils import escape

USER, OUT = sys.argv[1], sys.argv[2]
TOKEN = os.environ.get("GITHUB_TOKEN", "")

def get(url, accept="application/vnd.github+json", raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": "profile-stats", "Accept": accept})
    if TOKEN and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read().decode("utf-8")
    return body if raw else json.loads(body)

# ------------------------------------------------------------------ data
def fetch():
    user = get(f"https://api.github.com/users/{USER}")
    repos = get(f"https://api.github.com/users/{USER}/repos?per_page=100&type=owner")
    own = [r for r in repos if not r["fork"]]
    stars = sum(r["stargazers_count"] for r in own)
    langs = {}
    for r in own:
        if not r.get("language"):
            continue
        for k, v in get(r["languages_url"]).items():
            langs[k] = langs.get(k, 0) + v
    commits = get(f"https://api.github.com/search/commits?q=author:{USER}&per_page=1")["total_count"]
    prs = get(f"https://api.github.com/search/issues?q=author:{USER}+type:pr&per_page=1")["total_count"]

    html = get(f"https://github.com/users/{USER}/contributions", accept="text/html", raw=True)
    ids = {i: d for d, i in re.findall(r'data-date="(\d{4}-\d\d-\d\d)" id="([^"]+)"', html)}
    days = {}
    for i, tip in re.findall(r'for="([^"]+)"[^>]*>([^<]*)</tool-tip>', html):
        if i in ids:
            m = re.match(r"([\d,]+) contribution", tip)
            days[ids[i]] = int(m.group(1).replace(",", "")) if m else 0
    if len(days) < 300:
        raise RuntimeError(f"contribution calendar not parsed ({len(days)} days)")
    return dict(name=user.get("name") or USER, followers=user["followers"], repos=user["public_repos"],
                stars=stars, langs=langs, commits=commits, prs=prs, days=days)

def streaks(days):
    seq = sorted(days.items())
    longest = run = 0; best = cur_range = (None, None); start = None
    for d, n in seq:
        if n > 0:
            start = start or d; run += 1
            if run > longest:
                longest, best = run, (start, d)
        else:
            run, start = 0, None
    # current streak: count back from today (today may still be empty)
    i = len(seq) - 1
    if seq[i][1] == 0:
        i -= 1
    cur = 0; end = seq[i][0] if i >= 0 else None
    while i >= 0 and seq[i][1] > 0:
        cur += 1; i -= 1
    cur_range = (seq[i + 1][0], end) if cur else (None, None)
    return cur, cur_range, longest, best

# ------------------------------------------------------------------ drawing
MONO = "'JetBrains Mono','Fira Code',Consolas,'SF Mono',Menlo,'DejaVu Sans Mono',monospace"
BLUE, RED, YELLOW, GREEN = "#8ab4ff", "#ff9b8f", "#f5d76e", "#7ee787"
TXT, GREY, DIM, LINE, PANEL, CARD, BG = "#f3eeeb", "#ddd2cc", "#b9aba5", "#5e4d47", "#0e0a09", "#0e0a09", "#2b2321"
BG_IMG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "stats-bg.jpg")
LANG_COL = {"Java": "#b07219", "TypeScript": "#3178c6", "JavaScript": "#f1e05a", "HTML": "#e34c26", "CSS": "#663399",
            "Python": "#3572A5", "Kotlin": "#A97BFF", "Shell": "#89e051", "Dockerfile": "#384d54", "SCSS": "#c6538c",
            "Go": "#00ADD8", "C#": "#178600", "PHP": "#4F5D95", "Vue": "#41b883"}

o = []; add = o.append

def t(x, y, s, fill=TXT, size=13, weight=400, ls=0, anchor="start", extra=""):
    add(f'<text x="{x:.1f}" y="{y:.1f}" fill="{fill}" font-size="{size}" font-weight="{weight}" '
        f'letter-spacing="{ls}" text-anchor="{anchor}"{extra}>{escape(str(s))}</text>')

def label(x, y, s): t(x, y, s, fill=BLUE, size=11, weight=700, ls=2.6)

def panel(x, y, w, h):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{PANEL}" fill-opacity=".6" stroke="{LINE}" filter="url(#soft)"/>')

def fmt(n): return f"{n:,}"

def nice_date(d):
    return dt.date.fromisoformat(d).strftime("%b %d").replace(" 0", " ") if d else "-"

ICON = {
    "contrib": lambda c: "".join(f'<rect x="{x}" y="{y}" width="6" height="6" rx="1.5" fill="{c}" opacity="{op}"/>'
                                 for x, y, op in [(-7, -7, 1), (1, -7, .55), (-7, 1, .55), (1, 1, 1)]),
    "commit": lambda c: f'<circle r="4" fill="none" stroke="{c}" stroke-width="2"/><path d="M-9 0h5M4 0h5" stroke="{c}" stroke-width="2" stroke-linecap="round"/>',
    "pr": lambda c: (f'<circle cx="-5" cy="-6" r="2.4" fill="none" stroke="{c}" stroke-width="1.8"/><circle cx="-5" cy="6" r="2.4" fill="none" stroke="{c}" stroke-width="1.8"/>'
                     f'<circle cx="5" cy="6" r="2.4" fill="none" stroke="{c}" stroke-width="1.8"/><path d="M-5 -3.6v7.2M5 3.6V-3a3 3 0 0 0-3-3H-1" fill="none" stroke="{c}" stroke-width="1.8"/>'
                     f'<path d="M1 -8.5l-2.5 2.5L1 -3.5" fill="none" stroke="{c}" stroke-width="1.8" stroke-linejoin="round"/>'),
    "star": lambda c: f'<path d="M0-8.5l2.6 5.3 5.8.8-4.2 4.1 1 5.8L0 4.8l-5.2 2.7 1-5.8-4.2-4.1 5.8-.8z" fill="none" stroke="{c}" stroke-width="1.8" stroke-linejoin="round"/>',
    "repo": lambda c: f'<path d="M-6-8h10a2 2 0 0 1 2 2v14H-4a2 2 0 0 1-2-2z" fill="none" stroke="{c}" stroke-width="1.8" stroke-linejoin="round"/><path d="M-6 4a2 2 0 0 1 2-2h10" fill="none" stroke="{c}" stroke-width="1.8"/>',
    "people": lambda c: f'<circle cy="-3.5" r="3.6" fill="none" stroke="{c}" stroke-width="1.8"/><path d="M-7.5 8a7.5 6 0 0 1 15 0" fill="none" stroke="{c}" stroke-width="1.8" stroke-linecap="round"/>',
}

def odometer(x, y, value, size=26, color=TXT, delay=0.0):
    """Number whose digits roll into place like a meter."""
    s = fmt(value); cw = size * 0.6; lh = size * 1.15
    cid = f"od{len(o)}"
    add(f'<clipPath id="{cid}"><rect x="{x-2}" y="{y-size}" width="{len(s)*cw+6:.0f}" height="{lh+2:.0f}"/></clipPath>')
    add(f'<g clip-path="url(#{cid})">')
    for i, ch in enumerate(s):
        cx = x + i * cw
        if not ch.isdigit():
            t(cx, y, ch, fill=color, size=size, weight=700); continue
        d = int(ch); target = 10 + d
        col = "".join(f'<text x="{cx:.1f}" y="{y + k*lh:.1f}" fill="{color}" font-size="{size}" font-weight="700">{k % 10}</text>' for k in range(target + 1))
        add(f'<g>{col}<animateTransform attributeName="transform" type="translate" from="0 0" to="0 {-target*lh:.1f}" '
            f'dur="{1.4 + i*0.12:.2f}s" begin="{delay:.2f}s" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines=".15 .7 .2 1"/></g>')
    add('</g>')

def render(data):
    days = data["days"]
    seq = sorted(days.items())
    total = sum(n for _, n in seq)
    cur, cur_r, longest, best = streaks(days)
    today = dt.date.today().isoformat()
    W, H = 1000, 650

    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
        f'aria-label="GitHub stats for {escape(USER)}: {total} contributions in the last year, {data["commits"]} commits, '
        f'{data["prs"]} pull requests, {data["stars"]} stars, {data["repos"]} repositories, current streak {cur} days, longest {longest} days.">')
    add("""<style>
text{font-family:%s}
.r{opacity:0;animation:rise .8s cubic-bezier(.2,.7,.2,1) forwards;animation-delay:var(--d,0s)}
@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}
.cell{opacity:0;animation:pop .45s ease-out forwards;animation-delay:var(--d,0s)}
@keyframes pop{from{opacity:0}to{opacity:1}}
.pulse{animation:pulse 2.2s ease-in-out infinite}@keyframes pulse{0%%,100%%{opacity:.35}50%%{opacity:1}}
.ping{transform-box:fill-box;transform-origin:center;animation:ping 2.2s ease-out infinite}
@keyframes ping{from{transform:scale(1);opacity:.8}to{transform:scale(3.2);opacity:0}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;opacity:1!important}}
</style>""" % MONO)
    add('<defs><filter id="shadow" x="-10%" y="-10%" width="120%" height="125%"><feDropShadow dx="0" dy="10" stdDeviation="12" flood-color="#000" flood-opacity=".55"/></filter>'
        '<filter id="soft" x="-10%" y="-10%" width="120%" height="140%"><feDropShadow dx="0" dy="4" stdDeviation="4" flood-color="#000" flood-opacity=".45"/></filter>'
        f'<clipPath id="bgclip"><rect width="{W}" height="{H}" rx="22"/></clipPath></defs>')
    add(f'<rect width="{W}" height="{H}" rx="22" fill="{BG}"/>')
    if os.path.exists(BG_IMG):
        b64 = base64.b64encode(open(BG_IMG, "rb").read()).decode()
        add(f'<image clip-path="url(#bgclip)" href="data:image/jpeg;base64,{b64}" x="0" y="0" width="{W}" height="{H}" preserveAspectRatio="none"/>')
    add(f'<rect x="10" y="10" width="{W-20}" height="{H-20}" rx="18" fill="{CARD}" fill-opacity=".42" stroke="{LINE}" stroke-width="1.5" filter="url(#shadow)"/>')
    t(36, 41, f"{USER} / github.stats", fill=TXT, size=13)
    add(f'<circle class="pulse" cx="{W-180}" cy="36" r="4" fill="{GREEN}"/>')
    t(W-36, 41, f"updated {today}", fill=DIM, size=12, anchor="end")
    add(f'<line x1="28" y1="58" x2="{W-28}" y2="58" stroke="{LINE}"/>')

    # ---- stat tiles
    tiles = [("CONTRIBUTIONS", total, "contrib", BLUE, "last 12 months"), ("COMMITS", data["commits"], "commit", YELLOW, "all time, public"),
             ("PULL REQUESTS", data["prs"], "pr", RED, "all time"), ("STARS", data["stars"], "star", YELLOW, "on my repos"),
             ("REPOSITORIES", data["repos"], "repo", BLUE, "public"), ("FOLLOWERS", data["followers"], "people", RED, "on GitHub")]
    tx, ty, tw, th, gap = 40, 76, 143, 100, 12.4
    for i, (name, val, ic, col, sub) in enumerate(tiles):
        x = tx + i * (tw + gap); d = 0.15 + i * 0.12
        add(f'<g class="r" style="--d:{d:.2f}s">')
        panel(x, ty, tw, th)
        add(f'<rect x="{x+12}" y="{ty+12}" width="30" height="30" rx="8" fill="{col}" fill-opacity=".12"/>')
        add(f'<g transform="translate({x+27},{ty+27})">{ICON[ic](col)}</g>')
        t(x+50, ty+24, name, fill=GREY, size=9.5, weight=700, ls=1.2)
        t(x+50, ty+37, sub, fill=DIM, size=9)
        odometer(x+14, ty+76, val, size=24, color="#f4eaea", delay=d+0.2)
        add(f'<rect x="{x+12}" y="{ty+th-10}" width="0" height="3" rx="1.5" fill="{col}">'
            f'<animate attributeName="width" from="0" to="{tw-24}" dur="1.2s" begin="{d+0.3:.2f}s" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines=".2 .7 .2 1"/></rect>')
        add('</g>')

    # ---- contribution trend (weekly)
    LX, LW, RX, RW = 40, 600, 656, 304
    py, ph = 194, 196
    add('<g class="r" style="--d:.8s">')
    panel(LX, py, LW, ph)
    label(LX+18, py+26, "CONTRIBUTION.TREND")
    t(LX+LW-18, py+26, f"{fmt(total)} in the last year", fill=GREY, size=11, anchor="end")
    weeks = []
    for i in range(0, len(seq), 7):
        chunk = seq[i:i+7]; weeks.append((chunk[0][0], sum(n for _, n in chunk)))
    gx, gy, gw, gh = LX+44, py+44, LW-64, ph-80
    mx = max(1, max(n for _, n in weeks)); top = max(4, math.ceil(mx / 4) * 4)
    for k in range(5):
        yy = gy + gh - gh * k / 4
        add(f'<line x1="{gx}" y1="{yy:.1f}" x2="{gx+gw}" y2="{yy:.1f}" stroke="#3a302d"/>')
        t(gx-8, yy+4, int(top*k/4), fill=DIM, size=9, anchor="end")
    pts = [(gx + gw * i / (len(weeks)-1), gy + gh - gh * n / top) for i, (_, n) in enumerate(weeks)]
    def smooth(p):
        d = f"M{p[0][0]:.1f} {p[0][1]:.1f}"
        for (x0, y0), (x1, y1) in zip(p, p[1:]):
            mxp = (x0 + x1) / 2
            d += f" C{mxp:.1f} {y0:.1f} {mxp:.1f} {y1:.1f} {x1:.1f} {y1:.1f}"
        return d
    line = smooth(pts)
    add(f'<path d="{line} L{gx+gw:.1f} {gy+gh:.1f} L{gx:.1f} {gy+gh:.1f}Z" fill="{BLUE}" fill-opacity="0">'
        f'<animate attributeName="fill-opacity" from="0" to=".14" dur="1s" begin="2.2s" fill="freeze"/></path>')
    add(f'<path d="{line}" fill="none" stroke="{BLUE}" stroke-width="2.2" stroke-linejoin="round" pathLength="1" stroke-dasharray="1" stroke-dashoffset="1">'
        f'<animate attributeName="stroke-dashoffset" from="1" to="0" dur="2s" begin="1s" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines=".4 0 .2 1"/></path>')
    last_month = None
    for i, (d, _) in enumerate(weeks):
        m = d[:7]
        if m != last_month and i < len(weeks) - 2:
            last_month = m
            t(pts[i][0], gy+gh+16, dt.date.fromisoformat(d).strftime("%b"), fill=DIM, size=9, anchor="middle")
    pi = max(range(len(weeks)), key=lambda i: weeks[i][1]); px, pyy = pts[pi]
    add(f'<g opacity="0"><set attributeName="opacity" to="1" begin="2.6s"/>'
        f'<circle class="ping" cx="{px:.1f}" cy="{pyy:.1f}" r="4" fill="{RED}"/><circle cx="{px:.1f}" cy="{pyy:.1f}" r="4" fill="{RED}"/>'
        f'<text x="{px+8:.1f}" y="{pyy-6:.1f}" fill="{RED}" font-size="10" font-weight="700">peak {weeks[pi][1]}/wk</text></g>')
    add('</g>')

    # ---- streak ring
    add('<g class="r" style="--d:1s">')
    panel(RX, py, RW, ph)
    label(RX+18, py+26, "STREAK")
    cx, cy, r = RX+78, py+112, 50
    frac = cur / longest if longest else 0
    circ = 2 * math.pi * r
    add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#3a302d" stroke-width="9"/>')
    add(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{YELLOW}" stroke-width="9" stroke-linecap="round" '
        f'stroke-dasharray="{circ:.1f}" stroke-dashoffset="{circ:.1f}" transform="rotate(-90 {cx} {cy})">'
        f'<animate attributeName="stroke-dashoffset" from="{circ:.1f}" to="{circ*(1-frac):.1f}" dur="1.6s" begin="1.4s" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines=".2 .7 .2 1"/></circle>')
    odometer(cx - len(str(cur))*0.6*30/2, cy+8, cur, size=30, color="#f4eaea", delay=1.4)
    t(cx, cy+26, "days", fill=DIM, size=10, anchor="middle")
    sx = RX+152
    t(sx, py+70, "CURRENT", fill=YELLOW, size=10, weight=700, ls=1.5)
    t(sx, py+88, f"{cur} day{'s' if cur != 1 else ''}", fill=TXT, size=13, weight=700)
    t(sx, py+104, f"{nice_date(cur_r[0])} - {nice_date(cur_r[1])}" if cur else "start one today", fill=DIM, size=10)
    t(sx, py+134, "LONGEST", fill=RED, size=10, weight=700, ls=1.5)
    t(sx, py+152, f"{longest} days", fill=TXT, size=13, weight=700)
    t(sx, py+168, f"{nice_date(best[0])} - {nice_date(best[1])}", fill=DIM, size=10)
    add('</g>')

    # ---- heatmap
    hy, hh = 408, 196
    add('<g class="r" style="--d:1.2s">')
    panel(LX, hy, LW, hh)
    label(LX+18, hy+26, "CONTRIBUTION.MAP")
    nz = sorted(n for _, n in seq if n > 0)
    q = [nz[int(len(nz)*f)] for f in (.25, .5, .75)] if nz else [1, 2, 3]
    shades = ["#2a2321", "#1f3a66", "#2f5fa8", "#5a8fe0", BLUE]
    def lvl(n):
        if n <= 0: return 0
        return 1 + sum(n > v for v in q)
    step, cs = 10.2, 8
    hx0, hy0 = LX+50, hy+58
    first = dt.date.fromisoformat(seq[0][0])
    offset = (first.weekday() + 1) % 7  # weeks start on Sunday
    for name, row in (("Mon", 1), ("Wed", 3), ("Fri", 5)):
        t(LX+18, hy0 + row*step + 7, name, fill=DIM, size=9)
    last_m = None
    for i, (d, n) in enumerate(seq):
        k = i + offset; col, row = divmod(k, 7)
        x = hx0 + col*step; y = hy0 + row*step
        if row == 0 or i == 0:
            m = d[:7]
            if m != last_m and col < 52:
                last_m = m; t(x, hy0-8, dt.date.fromisoformat(d).strftime("%b"), fill=DIM, size=9)
        add(f'<rect class="cell" style="--d:{1.4 + col*0.03:.2f}s" x="{x:.1f}" y="{y:.1f}" width="{cs}" height="{cs}" rx="2" fill="{shades[lvl(n)]}"/>')
    lx = LX+LW-150; ly = hy+hh-24
    t(lx-6, ly+8, "less", fill=DIM, size=9, anchor="end")
    for i, c in enumerate(shades):
        add(f'<rect x="{lx + i*13}" y="{ly}" width="10" height="10" rx="2" fill="{c}"/>')
    t(lx + 5*13 + 4, ly+8, "more", fill=DIM, size=9)
    best_day = max(seq, key=lambda p: p[1])
    t(LX+18, hy+hh-16, f"best day: {best_day[1]} on {nice_date(best_day[0])}", fill=GREY, size=10)
    add('</g>')

    # ---- languages
    add('<g class="r" style="--d:1.4s">')
    panel(RX, hy, RW, hh)
    label(RX+18, hy+26, "TOP.LANGUAGES")
    tot_b = sum(data["langs"].values()) or 1
    top5 = sorted(data["langs"].items(), key=lambda kv: -kv[1])[:5]
    for i, (lang, b) in enumerate(top5):
        pct = 100 * b / tot_b; y = hy + 52 + i*28; col = LANG_COL.get(lang, GREY)
        add(f'<circle cx="{RX+24}" cy="{y-4}" r="4.5" fill="{col}"/>')
        t(RX+36, y, lang, fill=TXT, size=12)
        t(RX+RW-18, y, f"{pct:.1f}%", fill=GREY, size=11, anchor="end")
        add(f'<rect x="{RX+18}" y="{y+6}" width="{RW-36}" height="5" rx="2.5" fill="#3a302d"/>')
        add(f'<rect x="{RX+18}" y="{y+6}" width="0" height="5" rx="2.5" fill="{col}">'
            f'<animate attributeName="width" from="0" to="{max(3, (RW-36)*pct/100):.1f}" dur="1.2s" begin="{1.8 + i*0.15:.2f}s" fill="freeze" calcMode="spline" keyTimes="0;1" keySplines=".2 .7 .2 1"/></rect>')
    add('</g>')

    t(W/2, H-22, "auto-updated daily with GitHub Actions", fill=DIM, size=10, anchor="middle")
    add("</svg>")
    return "\n".join(o)

if __name__ == "__main__":
    try:
        svg = render(fetch())
    except Exception as e:  # keep the last good SVG
        print("stats update skipped:", e)
        sys.exit(0 if os.path.exists(OUT) else 1)
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    open(OUT, "w", encoding="utf-8").write(svg)
    print("wrote", OUT)
