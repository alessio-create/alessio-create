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

# ---- layout ----
W = 54  # characters in the info column
n = lambda x: f"{x:,}"

def row(key, value):
    dots = "." * max(1, W - len(key) - len(value) - 6)
    return [(". ", "dot"), (key, "key"), (": ", "dot"), (dots, "dot"), (" ", ""), (value, "val")]

def title(t, top=False):  # every line is W-1 characters wide
    lead = "" if top else "- "
    return [(lead, "dot"), (t, "head"), (" " + "─" * (W - 2 - len(lead) - len(t)), "dot")]

def stat(key, value, cls="num"):
    return [(". ", "dot"), (key, "key"), (": ", "dot"), (value, cls)]

blank = [(".", "dot")]
STATUS = "open for new builds"
PROMPT, CMD = "alessio@builder:~$ ", 'claude "build what\'s next"'  # CMD types itself, then erases
info = [
    title("github@" + login, top=True),
    row("OS", "Claude Code"),
    row("Uptime", "shipping since 2021"),
    row("Host", "Palermo, Italy"),
    row("Kernel", "performance marketer -> AI builder"),
    row("IDE", "Claude Code, Codex, Lovable"),
    blank,
    row("Languages.Programming", "English, Italian"),
    row("Languages.Agents", "skills, hooks, MCP"),
    row("Stack.Automation", "n8n, Make"),
    row("Stack.Ship", "Supabase, Vercel"),
    blank,
    title("Contact"),
    row("Website", "alessiodaleo.xyz"),
    row("LinkedIn", "alessiodaleo"),
    row("Instagram", "@alessiodaleo_ai"),
    row("Status", "  " + STATUS),  # the two spaces hold the pulsing dot, drawn as a circle
    blank,
    title("GitHub Stats"),
    stat("Repos", n(v["repositories"]["totalCount"])) + [(" | ", "dot")] + stat("PRs merged", n(v["pullRequests"]["totalCount"]))[1:],
    stat("Commits", n(commits)) + [(" | ", "dot")] + stat("by Claude", n(bot_commits))[1:],
    stat("Contributions", n(contributions)),
    stat("Lines of Code", n(added - deleted)) + [(" ( ", "dot"), (n(added) + "++", "add"), (", ", "dot"),
        (n(deleted) + "--", "del"), (" )", "dot")],
    blank,
    [("alessio@builder", "key"), (":", "dot"), ("~", "num"), ("$ ", "dot")],
]
STATUS_I = next(i for i, l in enumerate(info) if ("Status", "key") in l)
PROMPT_I = len(info) - 1

art = (HERE / "art.txt").read_text(encoding="utf-8").splitlines()
FS, LH, CW = 16, 20, 9.6          # font size, line height, JetBrains Mono advance (0.6em)
ART_X, PAD = 28, 28
INFO_X = ART_X + max(map(len, art)) * CW + 36
rows = max(len(art), len(info))
width = round(INFO_X + W * CW + PAD)
height = rows * LH + PAD * 2
info_top = PAD + (rows - len(info)) // 2 * LH   # center the info column against the art

font = base64.b64encode((HERE / "mono.ttf").read_bytes()).decode()
THEMES = {
    "dark":  dict(bg="#0E0F13", art="#F6F2E7", dot="#5B616E", key="#5B9BF5", val="#F6F2E7", head="#F6F2E7",
                  num="#E8F04B", add="#7FD88F", dl="#E7302F"),
    "light": dict(bg="#F6F2E7", art="#0E0F13", dot="#9A968A", key="#0F5FCC", val="#0E0F13", head="#0E0F13",
                  num="#0A3E8C", add="#1E7A34", dl="#C4231F"),
}

def svg(t):
    c = THEMES[t]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
           f'font-family="JBMono, Consolas, Menlo, monospace" font-size="{FS}" role="img" aria-label="{login} profile card">',
           f"<style>@font-face{{font-family:JBMono;src:url(data:font/ttf;base64,{font}) format('truetype')}}text{{font-variant-ligatures:none}}"
           f".dot{{fill:{c['dot']}}}.key{{fill:{c['key']}}}.val{{fill:{c['val']}}}.head{{fill:{c['head']}}}"
           f".num{{fill:{c['num']}}}.add{{fill:{c['add']}}}.del{{fill:{c['dl']}}}"
           # Glitch: a few rows jump sideways now and then (each on its own clock), and the whole face jolts.
           # The face also floats. Frame 0 is the still, whole face: viewers that freeze SVG images show it.
           f".a{{fill:{c['art']};fill-opacity:.9}}.rg{{animation:rg 7s steps(1) infinite}}"
           f"@keyframes rg{{0%{{transform:translateX({CW * 3}px)}}2%{{transform:translateX(-{CW * 2}px)}}4%,100%{{transform:none}}}}"
           ".gl{animation:gl 6s infinite}"
           "@keyframes gl{0%,90%,100%{transform:none}91%{transform:translateX(6px)}93%{transform:translateX(-4px)}95%{transform:none}}"
           ".float{animation:float 4s ease-in-out infinite}@keyframes float{50%{transform:translateY(-5px)}}"
           # Status dot pulses. The prompt "types" CMD: a background-coloured cover and the cursor slide right
           # together one char per step, uncovering the text; hold, slide back (erase), every 8s.
           f".live{{fill:{c['add']};animation:pulse 2s ease-in-out infinite}}"
           "@keyframes pulse{50%{opacity:.25}}"
           f".cmd{{fill:{c['val']}}}.typer{{animation:move 8s infinite}}"
           f".cur{{fill:{c['key']};animation:blink 1s steps(1) infinite}}"
           f"@keyframes move{{0%{{transform:none;animation-timing-function:steps({len(CMD)},end)}}"
           f"20%,85%{{transform:translateX({len(CMD) * CW}px)}}85%{{animation-timing-function:steps(8,end)}}"
           "92%,100%{transform:none}}"
           "@keyframes blink{50%{opacity:0}}"
           "@media (prefers-reduced-motion:reduce){.rg,.gl,.float,.live,.typer,.cur{animation:none}}</style>",
           f'<rect width="100%" height="100%" rx="14" fill="{c["bg"]}"/>']
    GLITCH = {3: (1.3, 7), 8: (3.1, 9), 13: (4.4, 6.5), 19: (5.7, 11), 23: (2.2, 8)}   # row: (delay s, period s)
    out.append('<g class="float"><g class="gl">')
    for i, l in enumerate(art):
        cls, st = ("a rg", f' style="animation-delay:{GLITCH[i][0]}s;animation-duration:{GLITCH[i][1]}s"') if i in GLITCH else ("a", "")
        out.append(f'<text class="{cls}"{st} x="{ART_X}" y="{PAD + (i + 1) * LH}" xml:space="preserve">{html.escape(l) or " "}</text>')
    out.append("</g></g>")
    out.append(f'<text x="{INFO_X:.0f}" y="{info_top}" xml:space="preserve">')
    for line in info:
        segs = "".join(f'<tspan class="{cls}">{html.escape(s)}</tspan>' if cls else html.escape(s) for s, cls in line)
        out.append(f'<tspan x="{INFO_X:.0f}" dy="{LH}">{segs}</tspan>')
    out.append("</text>")
    base = lambda i: info_top + (i + 1) * LH                 # baseline of info row i
    dot_x = INFO_X + (W - 1 - len(STATUS) - 2 + 0.5) * CW    # first of the two spaces before STATUS
    cmd_x = INFO_X + len(PROMPT) * CW
    out += [f'<circle class="live" cx="{dot_x:.1f}" cy="{base(STATUS_I) - FS * .32:.1f}" r="{FS * .3:.1f}"/>',
            f'<text class="cmd" x="{cmd_x:.1f}" y="{base(PROMPT_I)}" xml:space="preserve">{html.escape(CMD)}</text>',
            f'<g class="typer"><rect x="{cmd_x:.1f}" y="{base(PROMPT_I) - LH + 2}" width="{(len(CMD) + 1) * CW:.1f}" '
            f'height="{LH}" fill="{c["bg"]}"/>',
            f'<rect class="cur" x="{cmd_x:.1f}" y="{base(PROMPT_I) - FS * .8:.1f}" width="{CW:.1f}" height="{FS:.0f}"/></g>',
            "</svg>"]
    return "\n".join(out)

for t in THEMES:
    (HERE / f"{t}.svg").write_text(svg(t), encoding="utf-8")
print(f"repos {len(repos)} commits {commits} claude {bot_commits} +{added} -{deleted} contributions {contributions}")
