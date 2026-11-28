# Draws the profile card (card/dark.svg, card/light.svg): who I am, what I did, live GitHub stats.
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

# ---- card ----
# Who I am, what I did, live GitHub stats. Moving parts: one line types my skills on a loop, the status dot pulses.
n = lambda x: f"{x:,}"
NAME, ROLE, STATUS = "Alessio D'Aleo", "AI Builder · Palermo, Italy", "open for new builds"
SKILLS = ["building AI agents", "automating operations", "shipping websites that convert", "connecting tools via MCP"]
TILES = [("25+", "law firms served"), ("16", "websites in 3 months"), ("12", "AI agents in one team"),
         (n(v["pullRequests"]["totalCount"]), "pull requests merged")]   # the last tile is live
STATS = (f"GitHub · {n(v['repositories']['totalCount'])} repos · {n(commits)} commits (+{n(bot_commits)} by Claude)"
         f" · {n(added - deleted)} lines of code · {n(contributions)} contributions")

THEMES = {
    "dark":  dict(bg="#0E0F13", tile="#161820", line="#262A35", text="#F6F2E7", muted="#8B919E", accent="#5B9BF5", live="#7FD88F"),
    "light": dict(bg="#F6F2E7", tile="#EFE9DA", line="#DDD5C2", text="#0E0F13", muted="#6B6658", accent="#0F5FCC", live="#1E7A34"),
}
W, H, PAD, GAP = 1000, 330, 32, 16
font = base64.b64encode((HERE / "mono.ttf").read_bytes()).decode()
TYPE_FS, CYCLE = 18, 4 * len(SKILLS)          # each phrase owns a 4s window: type, hold, erase
TCW = TYPE_FS * .6
TX, TY = PAD + 2.4 * TCW, 148                 # phrases start after "> "

def typing(c):
    """Phrase k shows only in its window; a bg-coloured cover + cursor slide right one char per step to reveal it."""
    css, out = [], []
    for k, p in enumerate(SKILLS):
        L = len(p)
        a0 = k * 25                                   # one shared 16s timeline, no delays: phrase k owns [a0, a0+25)%
        vis = (f"0%,24.9%{{opacity:1}}25%,100%{{opacity:0}}" if k == 0 else
               f"0%,{a0 - .1}%{{opacity:0}}{a0}%,{a0 + 24.9}%{{opacity:1}}{a0 + 25}%,100%{{opacity:0}}")
        css.append(f".w{k}{{animation:w{k} {CYCLE}s infinite}}@keyframes w{k}{{{vis}}}"
                   f".m{k}{{animation:m{k} {CYCLE}s infinite}}"
                   f"@keyframes m{k}{{0%,{a0}%{{transform:none;animation-timing-function:steps({L},end)}}"
                   f"{a0 + 12}%,{a0 + 21}%{{transform:translateX({L * TCW:.1f}px);animation-timing-function:steps({L},end)}}"
                   f"{a0 + 24.9}%,100%{{transform:none}}}}")
        out.append(f'<g class="w{k}"><text x="{TX:.1f}" y="{TY}" font-size="{TYPE_FS}" fill="{c["text"]}">{html.escape(p)}</text>'
                   f'<g class="m{k}"><rect x="{TX:.1f}" y="{TY - 20}" width="{(L + 1) * TCW:.1f}" height="28" fill="{c["bg"]}"/>'
                   f'<rect class="cur" x="{TX:.1f}" y="{TY - 15}" width="{TCW:.1f}" height="19" fill="{c["accent"]}"/></g></g>')
    return "".join(css), "".join(out)

def svg(t):
    c = THEMES[t]
    tcss, tsvg = typing(c)
    tw = (W - 2 * PAD - 3 * GAP) / 4
    tiles = "".join(
        f'<rect x="{PAD + i * (tw + GAP):.1f}" y="182" width="{tw:.1f}" height="88" rx="10" fill="{c["tile"]}" stroke="{c["line"]}"/>'
        f'<text x="{PAD + i * (tw + GAP) + 18:.1f}" y="226" font-size="30" fill="{c["accent"]}">{html.escape(num)}</text>'
        f'<text x="{PAD + i * (tw + GAP) + 18:.1f}" y="253" font-size="13" fill="{c["muted"]}">{html.escape(label)}</text>'
        for i, (num, label) in enumerate(TILES))
    pill_w = len(STATUS) * 8.4 + 52
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'font-family="JBMono, Consolas, Menlo, monospace" role="img" aria-label="{NAME}, {ROLE}">',
        f"<style>@font-face{{font-family:JBMono;src:url(data:font/ttf;base64,{font}) format('truetype')}}"
        f"text{{font-variant-ligatures:none}}{tcss}"
        ".cur{animation:blink 1s steps(1) infinite}@keyframes blink{50%{opacity:0}}"
        ".live{animation:pulse 2s ease-in-out infinite}@keyframes pulse{50%{opacity:.3}}"
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}}</style>",
        f'<rect width="100%" height="100%" rx="16" fill="{c["bg"]}" stroke="{c["line"]}"/>',
        f'<text x="{PAD}" y="74" font-size="32" fill="{c["text"]}">{html.escape(NAME)}</text>',
        f'<text x="{PAD}" y="106" font-size="16" fill="{c["muted"]}">{html.escape(ROLE)}</text>',
        f'<text x="{PAD}" y="{TY}" font-size="{TYPE_FS}" fill="{c["accent"]}">&gt;</text>', tsvg,
        f'<rect x="{W - PAD - pill_w:.0f}" y="44" width="{pill_w:.0f}" height="34" rx="17" fill="{c["tile"]}" stroke="{c["line"]}"/>',
        f'<circle class="live" cx="{W - PAD - pill_w + 22:.0f}" cy="61" r="5" fill="{c["live"]}"/>',
        f'<text x="{W - PAD - pill_w + 36:.0f}" y="66" font-size="14" fill="{c["text"]}">{STATUS}</text>',
        tiles,
        f'<text x="{PAD}" y="306" font-size="13" fill="{c["muted"]}">{html.escape(STATS)}</text>',
        "</svg>"])

for t in THEMES:
    (HERE / f"{t}.svg").write_text(svg(t), encoding="utf-8")
print(f"repos {len(repos)} commits {commits} claude {bot_commits} +{added} -{deleted} contributions {contributions}")
