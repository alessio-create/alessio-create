# Draws the neofetch-style profile card (card/dark.svg, card/light.svg) with live GitHub stats.
# Needs GH_TOKEN: a classic token with `repo` + `read:user`, so private repos are counted.
# Runs daily from .github/workflows/card.yml. Locally: GH_TOKEN=$(gh auth token) py card/today.py
import base64, datetime, html, json, os, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
TOKEN = os.environ.get("GH_TOKEN")
if not TOKEN:
    print("GH_TOKEN missing: keeping the last card"); sys.exit(0)

def api(url, body=None):
    req = urllib.request.Request(
        url if url.startswith("http") else "https://api.github.com" + url,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"bearer {TOKEN}", "User-Agent": "profile-card"})
    with urllib.request.urlopen(req) as r:
        return r.status, (json.loads(r.read() or b"null"))

def gql(q):
    _, d = api("/graphql", {"query": q})
    if d.get("errors"): sys.exit(d["errors"])
    return d["data"]

# ---- stats ----
v = gql("""{ viewer { login createdAt
  repositories(ownerAffiliations: OWNER) { totalCount }
  pullRequests(states: MERGED) { totalCount } } }""")["viewer"]
login = v["login"]

contributions, year = 0, int(v["createdAt"][:4])
now = datetime.datetime.now(datetime.timezone.utc)
while year <= now.year:  # the contribution calendar is limited to one year per query
    d = gql(f'{{ viewer {{ contributionsCollection(from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z") '
            '{ contributionCalendar { totalContributions } } } }')
    contributions += d["viewer"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]
    year += 1

repos, page = [], 1
while True:
    _, batch = api(f"/user/repos?affiliation=owner&per_page=100&page={page}")
    repos += batch; page += 1
    if len(batch) < 100: break

MINE = {login, "Alessiodaleo"}  # both of my GitHub accounts; commits made with my personal email land on the second
BOTS = {"claude"}                 # commits Claude made for me: counted apart, and in lines of code
commits = bot_commits = added = deleted = 0
for r in repos:
    for _ in range(8):  # GitHub answers 202 while it computes the stats: retry
        status, stats = api(f"/repos/{r['full_name']}/stats/contributors")
        if status != 202: break
        time.sleep(4)
    if status == 202: print("skipped (stats still computing):", r["full_name"])  # next run catches it
    for s in stats or []:
        who = (s.get("author") or {}).get("login")
        if who in MINE | BOTS:
            if who in MINE: commits += s["total"]
            else: bot_commits += s["total"]
            added += sum(w["a"] for w in s["weeks"])
            deleted += sum(w["d"] for w in s["weeks"])

# ---- shipping history (real data for the history chart) ----
monthly = {}                                       # "YYYY-MM" -> contributions
year = int(v["createdAt"][:4])
while year <= now.year:
    d = gql(f'{{ viewer {{ contributionsCollection(from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z") '
            '{ contributionCalendar { weeks { contributionDays { date contributionCount } } } } } }')
    for w in d["viewer"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
        for day in w["contributionDays"]:
            if day["date"] <= now.strftime("%Y-%m-%d"):
                monthly[day["date"][:7]] = monthly.get(day["date"][:7], 0) + day["contributionCount"]
    year += 1
months = sorted(k for k in monthly if k >= v["createdAt"][:7])
prs = {}
for m in months:                                   # merged PRs per month (search API allows ~30 calls a minute)
    y, mo = map(int, m.split("-"))
    last = (datetime.date(y + (mo == 12), mo % 12 + 1, 1) - datetime.timedelta(days=1)).day
    _, r = api(f"/search/issues?q=is:pr+author:{login}+is:merged+merged:{m}-01..{m}-{last:02d}&per_page=1")
    prs[m] = r["total_count"]
    time.sleep(2.2)

# ---- layout: a terminal window, the way CLI tools greet you ----
n = lambda x: f"{x:,}"
CW, LH, FS = 9.6, 22, 16                           # JetBrains Mono advance (0.6em), line height, font size
BOX = 1.32                                          # block and box glyphs span the full 1.32em: rows touch at this line height
COL = 46                                            # characters inside each box

# "BUILDER" in a solid block-letter terminal banner (figlet "ANSI Regular" style), built letter by letter
GLYPHS = {
    "B": ["██████  ", "██   ██ ", "██████  ", "██   ██ ", "██████  "],
    "U": ["██    ██ ", "██    ██ ", "██    ██ ", "██    ██ ", " ██████  "],
    "I": ["██ ", "██ ", "██ ", "██ ", "██ "],
    "L": ["██      ", "██      ", "██      ", "██      ", "███████ "],
    "D": ["██████  ", "██   ██ ", "██   ██ ", "██   ██ ", "██████  "],
    "E": ["███████ ", "██      ", "█████   ", "██      ", "███████ "],
    "R": ["██████  ", "██   ██ ", "██████  ", "██   ██ ", "██   ██ "],
}
BANNER = ["".join(GLYPHS[ch][r] for ch in "BUILDER").rstrip() for r in range(5)]
CELL_W, CELL_H = 15, 30                             # one terminal cell, 1:2 like a real terminal
BW = max(map(len, BANNER)) * CELL_W

def banner_svg(c):
    """Each run of blocks is one crisp rect (no glyph seams): a soft offset shadow, then the shimmering face."""
    runs = []
    for r, line in enumerate(BANNER):
        col = 0
        while col < len(line):
            if line[col] == "█":
                start = col
                while col < len(line) and line[col] == "█": col += 1
                runs.append((BX + start * CELL_W, B_TOP + r * CELL_H, (col - start) * CELL_W))
            else:
                col += 1
    shadow = "".join(f'<rect x="{x + 5:.0f}" y="{y + 5:.0f}" width="{w}" height="{CELL_H}" fill="{c["frame"]}"/>' for x, y, w in runs)
    face = "".join(f'<rect x="{x:.0f}" y="{y:.0f}" width="{w}" height="{CELL_H}"/>' for x, y, w in runs)
    return f'<g opacity=".55">{shadow}</g><g fill="url(#sh)" shape-rendering="crispEdges">{face}</g>'


def row(key, value):
    dots = "." * max(1, COL - len(key) - len(value) - 6)
    return [("", ""), (key, "key"), (": ", "dot"), (dots, "dot"), (" ", ""), (value, "val")]

def stat(key, value, cls="num"):
    return [("", ""), (key, "key"), (": ", "dot"), (value, cls)]

def box(name, lines):
    """A rounded terminal box drawn with box characters: ╭─ name ──╮ │ … │ ╰──╯ (inner width COL)."""
    top = [("╭─ ", "frame"), (name, "head"), (" " + "─" * (COL - len(name) - 1) + "╮", "frame")]
    body = []
    for l in lines:
        used = sum(len(s) for s, _ in l)
        body.append([("│ ", "frame")] + l + [(" " * max(0, COL - used) + " │", "frame")])
    return [top] + body + [[("╰" + "─" * (COL + 2) + "╯", "frame")]]

STATUS = "● open for new builds"
PROMPT, CMD = "alessio@builder:~$ ", 'claude "build what\'s next"'
left = box("System", [
    row("OS", "Claude Code"),
    row("Uptime", "shipping since 2021"),
    row("Host", "Palermo, Italy"),
    row("Kernel", "marketer -> AI builder"),
    row("IDE", "Claude Code, Codex, Lovable"),
    row("Agents", "skills, hooks, MCP"),
    row("Automation", "n8n, Make"),
    row("Ship", "Supabase, Vercel"),
    row("Languages", "English, Italian"),
    row("Status", STATUS)[:-1] + [("● ", "add live"), (STATUS[2:], "val")],
])
right = box("GitHub", [
    stat("Repos", n(v["repositories"]["totalCount"])) + [(" | ", "dot")] + stat("PRs merged", n(v["pullRequests"]["totalCount"]))[1:],
    stat("Commits", n(commits)) + [(" | ", "dot")] + stat("by Claude", n(bot_commits))[1:],
    stat("Contributions", n(contributions)),
    stat("Lines of code", n(added - deleted)),
    stat("Diff", "+" + n(added), "add") + [(" ", ""), ("-" + n(deleted), "del")],
]) + box("Contact", [
    row("Website", "alessiodaleo.xyz"),
    row("LinkedIn", "alessiodaleo"),
    row("Instagram", "@alessiodaleo_ai"),
])

W, PAD = 1100, 48
BAR = 40                                            # window title bar
BX = (W - BW) / 2
B_TOP = BAR + 44                                    # top of the banner's first row
SUB_Y = B_TOP + len(BANNER) * CELL_H + 44
GRID_TOP = SUB_Y + 30                               # top of the boxes
BOXW = (COL + 4) * CW
X1, X2 = PAD, W - PAD - BOXW
ROWS = max(len(left), len(right))
PROMPT_Y = GRID_TOP + ROWS * FS * BOX + 40
H = int(PROMPT_Y + 32)
font = base64.b64encode((HERE / "mono.ttf").read_bytes()).decode()

THEMES = {   # base = the banner's own colour; the band is the site's blue -> yellow -> red sweep
    "dark":  dict(bg="#0E0F13", bar="#16181F", line="#262A35", base="#F6F2E7", dot="#5B616E", key="#5B9BF5", val="#F6F2E7",
                  head="#F6F2E7", num="#E8F04B", add="#7FD88F", dl="#E7302F", muted="#8B919E", frame="#3A4150"),
    "light": dict(bg="#F6F2E7", bar="#EFE9DA", line="#DDD5C2", base="#0E0F13", dot="#9A968A", key="#0F5FCC", val="#0E0F13",
                  head="#0E0F13", num="#0A3E8C", add="#1E7A34", dl="#C4231F", muted="#6B6658", frame="#B8AF9A"),
}

def lines_text(lines, x, top, size, lh, classes=True, fill=None):
    """One <text> per block of lines; each line a tspan at the same x, lh apart. top = top of the first row."""
    asc = size * 1.02                               # baseline sits 1.02em below the row top (font ascent)
    out = [f'<text x="{x:.1f}" y="{top + asc - lh:.1f}" font-size="{size}" xml:space="preserve"'
           + (f' fill="{fill}"' if fill else "") + ">"]
    for line in lines:
        if isinstance(line, str):
            segs = html.escape(line)
        else:
            segs = "".join(f'<tspan class="{k}">{html.escape(s)}</tspan>' if k else html.escape(s) for s, k in line)
        out.append(f'<tspan x="{x:.1f}" dy="{lh:.2f}">{segs or " "}</tspan>')
    return "".join(out) + "</text>"

def svg(t):
    c = THEMES[t]
    cmd_x = PAD + len(PROMPT) * CW
    css = (f"@font-face{{font-family:JBMono;src:url(data:font/ttf;base64,{font}) format('truetype')}}text{{font-variant-ligatures:none}}"
           + "".join(f".{k}{{fill:{c[k]}}}" for k in ("dot", "key", "val", "head", "num", "add", "frame")) + f".del{{fill:{c['dl']}}}"
           + ".blink{animation:blink 1.1s steps(1) infinite}@keyframes blink{50%{opacity:0}}"
           + ".live{animation:live 2s ease-in-out infinite}@keyframes live{50%{fill-opacity:.25}}"
           + f".typer{{animation:move 8s infinite}}@keyframes move{{0%{{transform:none;animation-timing-function:steps({len(CMD)},end)}}"
           + f"20%,85%{{transform:translateX({len(CMD) * CW}px)}}85%{{animation-timing-function:steps(8,end)}}92%,100%{{transform:none}}}}"
           + "@media (prefers-reduced-motion:reduce){.blink,.typer,.live{animation:none}}")
    # shimmer, as on alessiodaleo.xyz: a gradient 3x the banner's width; a narrow blue/yellow/red band slides across it
    grad = (f'<linearGradient id="sh" gradientUnits="userSpaceOnUse" x1="{BX:.0f}" y1="0" x2="{BX + 3 * BW:.0f}" y2="0">'
            f'<stop offset="0" stop-color="{c["base"]}"/><stop offset=".43" stop-color="{c["base"]}"/>'
            '<stop offset=".475" stop-color="#0F5FCC"/><stop offset=".5" stop-color="#E8F04B"/><stop offset=".525" stop-color="#E7302F"/>'
            f'<stop offset=".57" stop-color="{c["base"]}"/><stop offset="1" stop-color="{c["base"]}"/>'
            f'<animateTransform attributeName="gradientTransform" type="translate" values="0 0;{-2 * BW:.0f} 0;{-2 * BW:.0f} 0" '
            'keyTimes="0;.7;1" calcMode="spline" keySplines=".45 0 .55 1;0 0 1 1" dur="6s" repeatCount="indefinite"/></linearGradient>')
    dots = "".join(f'<circle cx="{PAD - 20 + i * 20}" cy="{BAR / 2}" r="6" fill="{col}"/>'
                   for i, col in enumerate(("#E7302F", "#E8F04B", "#7FD88F")))
    sub = "AI builder · agents, automations, acquisition systems"
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="JBMono, Consolas, Menlo, monospace" role="img" aria-label="BUILDER: {login} terminal card with live GitHub stats">',
        f"<style>{css}</style><defs>{grad}</defs>",
        f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="14" fill="{c["bg"]}" stroke="{c["line"]}"/>',
        f'<path d="M.5 {BAR}V14.5A14 14 0 0 1 14.5 .5H{W - 14.5}A14 14 0 0 1 {W - .5} 14.5V{BAR}Z" fill="{c["bar"]}"/>',
        f'<line x1="0" y1="{BAR}" x2="{W}" y2="{BAR}" stroke="{c["line"]}"/>', dots,
        f'<text x="{W / 2:.0f}" y="{BAR / 2 + 5}" text-anchor="middle" font-size="13" fill="{c["muted"]}">alessio@builder: ~ (zsh)</text>',
        banner_svg(c),
        f'<text x="{W / 2:.0f}" y="{SUB_Y:.0f}" text-anchor="middle" font-size="15" fill="{c["muted"]}">{html.escape(sub)}</text>',
        lines_text(left, X1, GRID_TOP, FS, FS * BOX),
        lines_text(right, X2, GRID_TOP, FS, FS * BOX),
        f'<text x="{PAD}" y="{PROMPT_Y:.0f}" font-size="{FS}" xml:space="preserve"><tspan class="key">alessio@builder</tspan>'
        f'<tspan class="dot">:</tspan><tspan class="num">~</tspan><tspan class="dot">$ </tspan></text>',
        f'<text x="{cmd_x:.1f}" y="{PROMPT_Y:.0f}" font-size="{FS}" class="val" xml:space="preserve">{html.escape(CMD)}</text>',
        f'<g class="typer"><rect x="{cmd_x:.1f}" y="{PROMPT_Y - LH + 4:.0f}" width="{(len(CMD) + 1) * CW:.1f}" height="{LH + 4}" fill="{c["bg"]}"/>',
        f'<rect class="blink" x="{cmd_x:.1f}" y="{PROMPT_Y - FS * .8:.1f}" width="{CW:.1f}" height="{FS:.0f}" fill="{c["key"]}"/></g>',
        "</svg>"])

def chart(t):
    """Shipping history: contributions and merged PRs per month, two panels, terminal style. Real data only."""
    c = THEMES[t]
    CWID, PH, GAP, TOP = W - 2 * PAD, 200, 56, 70
    def panel(y0, label, series, colour):
        vals = [series.get(m, 0) for m in months]
        top = max(vals + [1]); step = max(1, -(-top // 4))
        px = lambda i: PAD + 50 + i * (CWID - 70) / max(1, len(vals) - 1)
        py = lambda val: y0 + PH - val / (step * 4) * PH
        g = [f'<text x="{PAD}" y="{y0 - 18}" font-size="16" class="head">{label}</text>']
        for k in range(5):
            yy = y0 + PH - k * PH / 4
            g.append(f'<line x1="{PAD + 40}" y1="{yy:.1f}" x2="{W - PAD}" y2="{yy:.1f}" stroke="{c["line"]}" stroke-dasharray="4 5"/>'
                     f'<text x="{PAD + 30}" y="{yy + 4:.1f}" font-size="12" text-anchor="end" class="dot">{n(k * step)}</text>')
        pts = " ".join(f"{px(i):.1f},{py(val):.1f}" for i, val in enumerate(vals))
        g.append(f'<polyline points="{pts}" fill="none" stroke="{colour}" stroke-width="2.5" stroke-linejoin="round"/>')
        for i, val in enumerate(vals):
            last = i == len(vals) - 1
            cls = ' class="live"' if last else ""
            g.append(f'<circle{cls} cx="{px(i):.1f}" cy="{py(val):.1f}" r="{6 if last else 4.5}" '
                     f'fill="{c["bg"]}" stroke="{colour}" stroke-width="2.5"><title>{months[i]}: {n(val)}</title></circle>')
        every = max(1, len(months) // 8)
        for i, m in enumerate(months):
            if i % every == 0 or i == len(months) - 1:
                g.append(f'<text x="{px(i):.1f}" y="{y0 + PH + 22}" font-size="12" text-anchor="middle" class="dot">{m}</text>')
        return "".join(g)
    H2 = TOP + 36 + 2 * PH + GAP + 30 + 48
    css = (f"@font-face{{font-family:JBMono;src:url(data:font/ttf;base64,{font}) format('truetype')}}"
           + "".join(f".{k}{{fill:{c[k]}}}" for k in ("dot", "head")) + ".live{animation:pulse 2s ease-in-out infinite}"
           "@keyframes pulse{50%{opacity:.35}}@media (prefers-reduced-motion:reduce){.live{animation:none}}")
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H2}" viewBox="0 0 {W} {H2}" '
        f'font-family="JBMono, Consolas, Menlo, monospace" role="img" aria-label="Shipping history: contributions and merged pull requests per month">',
        f"<style>{css}</style>",
        f'<rect x=".5" y=".5" width="{W - 1}" height="{H2 - 1}" rx="14" fill="{c["bg"]}" stroke="{c["line"]}"/>',
        f'<text x="{PAD}" y="40" font-size="18"><tspan fill="{c["key"]}">$</tspan><tspan class="head"> git log --shipping-history</tspan></text>',
        panel(TOP + 36, "Contributions per month", monthly, c["key"]),
        panel(TOP + 36 + PH + GAP + 30, "Pull requests merged per month", prs, c["dl"]),
        "</svg>"])

for t in THEMES:
    (HERE / f"{t}.svg").write_text(svg(t), encoding="utf-8")
    (HERE / f"history-{t}.svg").write_text(chart(t), encoding="utf-8")
print(f"repos {len(repos)} commits {commits} claude {bot_commits} +{added} -{deleted} contributions {contributions} months {len(months)}")
