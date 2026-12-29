"""Ghost debugging, played on a GitHub contribution graph.

Reads the last year of contributions for GITHUB_REPOSITORY_OWNER and writes
game-light.svg and game-dark.svg into board/. Needs only Python and GITHUB_TOKEN.
Local test without a token: python game/make_game.py days.csv  (date,count per line)
"""
import csv, datetime as dt, json, math, os, random, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FONT = (ROOT / "font.css").read_text().strip()
GRID, TOP, MARGIN = 15, 45, 2       # cell size, space for the score, empty rows around the graph
PIXEL = 3                           # size of one ghost pixel
THEMES = {
    "light": dict(ink="#1a1b19", mute="#66676b", grid="#e4e4e6", paper="#ffffff", line="#1a1b19",
                  levels=[None, "#d2d2d5", "#a6a7ab", "#66676b", "#1a1b19"]),
    "dark": dict(ink="#f4f4f4", mute="#9b9ca0", grid="#22262c", paper="#0d1117", line="#0d1117",
                 levels=[None, "#363a40", "#5f6267", "#a0a1a5", "#f4f4f4"]),
}
GHOST = """
......kkkk.......
.....kwwggk......
....kwwwwggk.....
.kk.kwwwwwgk.kk..
kwgkwkwkwwgkkwgk.
kwwkwkwkwwgkwwgk.
.kwgwkwkwwgwwgk..
.kwwwwwwwwwwwgk..
..kwwwkwwwwwgk...
..kwwwkwwwwgk....
...kwwwwwwggkkkk.
...kwwwwwwwgkwwwk
....kwwwwwwwwwgkk
.....kgwwwwwwgk..
......kkggggkk...
........kkkk.....""".split()
BUG = ["#...#", ".###.", "#####", ".###.", "#####", "#.#.#"]


def from_github(login, token):
    query = """query($login:String!){user(login:$login){contributionsCollection{contributionCalendar{
      totalContributions weeks{contributionDays{date contributionCount contributionLevel}}}}}}"""
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query, "variables": {"login": login}}).encode(),
        {"Authorization": f"bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return parse(json.load(response))


def parse(data):
    if data.get("errors"):
        sys.exit(f"GitHub returned an error: {data['errors']}")
    names = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    return [[(dt.date.fromisoformat(d["date"]).isoweekday() % 7, d["contributionCount"], names.index(d["contributionLevel"]))
             for d in w["contributionDays"]] for w in weeks]


def from_csv(path):
    counts = {row[0]: int(row[1]) for row in csv.reader(open(path)) if row}
    end = dt.date.fromisoformat(max(counts))
    start = end - dt.timedelta(days=end.isoweekday() % 7 + 52 * 7)
    top, weeks = sorted(counts.values())[int(len(counts) * .9)], []
    for i in range((end - start).days + 1):
        day = start + dt.timedelta(days=i)
        if i % 7 == 0:
            weeks.append([])
        n = counts.get(str(day), 0)
        weeks[-1].append((i % 7, n, min(4, math.ceil(4 * n / top)) if n else 0))
    return weeks


def pick_targets(cells, k, rng):
    """Busiest days first, kept apart, then ordered so the ghost keeps crossing the board."""
    chosen = []
    for gap in (6, 4, 2, 1):
        for c in sorted(cells, key=lambda c: -c[2]):
            if len(chosen) < k and c not in chosen and all(math.dist(c[:2], o[:2]) >= gap for o in chosen):
                chosen.append(c)
    order = [chosen.pop(rng.randrange(len(chosen)))] if chosen else []
    while chosen:
        far = sorted(chosen, key=lambda c: abs(math.dist(c[:2], order[-1][:2]) - 14))
        order.append(far[0]); chosen.remove(far[0])
    return order


def squares(rows, char, size, x, y):
    return "".join(f"M{x + i * size} {y + j * size}h{size}v{size}h-{size}z"
                   for j, row in enumerate(rows) for i, c in enumerate(row) if c == char)


def render(weeks, theme, kills=12):
    cols, rows = 55, 7 + 2 * MARGIN
    width, height = cols * GRID + 1, TOP + rows * GRID + 1
    x0, y0 = GRID * (1 + 53 - len(weeks)), TOP + MARGIN * GRID
    rng = random.Random(sum(n for w in weeks for _, n, _ in w))
    centre = lambda col, row: (x0 + col * GRID + 8, y0 + row * GRID + 8)
    paths, active = [""] * 5, []
    for col, week in enumerate(weeks):
        for row, n, level in week:
            paths[level] += f"M{x0 + col * GRID + 1} {y0 + row * GRID + 1}h14v14h-14z"
            if n:
                active.append((col, row, n))
    if not active:      # an empty graph still gets a game
        active = [(rng.randrange(len(weeks)), rng.randrange(7), 1) for _ in range(kills)]

    # Timeline, in seconds: float to each bug, say boo, move on.
    home = (width // 2, y0 + 3 * GRID + 8)
    now, here, bugs, moves = 1.2, home, [], [(0, home, 1)]
    for col, row, _ in pick_targets(active, kills, rng):
        cx, cy = centre(col, row)
        side = 1 if here[0] >= cx else -1                       # 1: bug on the ghost's left, the way it faces
        if not 40 < cx + side * 40 < width - 40:
            side = -side
        stop = (cx + side * 40, min(max(cy, TOP + 40), height - 28))
        arrive = now + .7 + math.dist(here, stop) / 420
        moves += [(now, here, moves[-1][2]), (arrive, stop, side)]
        bugs.append((arrive + .15, cx, cy, side, stop)); now, here = arrive + 1, stop
    moves += [(now, here, moves[-1][2]), (now + 1.2, home, 1)]
    total = now + 2.6
    pc = lambda t: f"{max(0, min(100, 100 * t / total)):.2f}%"

    pos = flip = ""
    for i, (t, (x, y), side) in enumerate(moves):
        pos += f"{pc(t)}{{transform:translate({x}px,{y}px);animation-timing-function:cubic-bezier(.5,0,.3,1)}}"
        if i and moves[i - 1][1] != (x, y):
            flip += f"{pc(moves[i - 1][0] + .01)}{{transform:scaleX({side})}}"
    css = [f"@keyframes pos{{{pos}100%{{transform:translate({home[0]}px,{home[1]}px)}}}}@keyframes flip{{0%{{transform:none}}{flip}100%{{transform:none}}}}"
           f".pos{{animation:pos {total:.2f}s infinite}}.flip{{animation:flip {total:.2f}s step-end infinite}}"
           f"@keyframes bob{{50%{{transform:translateY({PIXEL}px)}}}}.bob{{animation:bob 1.6s step-end infinite}}"
           "@keyframes wag{50%{transform:scaleX(-1)}}.wag{animation:wag .36s step-end infinite}"]

    bug, crawl, boo, score = squares(BUG, "#", 2, -5, -6), "", "", ""
    for i, (hit, x, y, side, (gx, gy)) in enumerate(bugs):
        above = y < y0 + 3.5 * GRID
        sx = min(max(x + rng.choice((-1, 1)) * rng.randrange(28, 70), 24), width - 24)
        sy, born, turn = (TOP + 8 if above else height - 9), max(.05, hit - 3.4), 0 if above else 180
        css.append(f"@keyframes w{i}{{0%,{pc(born)}{{transform:translate({sx}px,{sy}px);opacity:0;animation-timing-function:steps(12,end)}}{pc(born + .3)}{{opacity:1}}"
                   f"{pc(hit)}{{transform:translate({x}px,{y}px);opacity:1;animation-timing-function:cubic-bezier(.2,.7,.4,1)}}"
                   f"{pc(hit + .22)}{{transform:translate({x - 10 * side}px,{y - 16}px) rotate({-90 * side}deg);opacity:1;animation-timing-function:ease-in}}"
                   f"{pc(hit + .8)},100%{{transform:translate({x - 26 * side}px,{y + 46}px) rotate({-180 * side}deg);opacity:0}}}}"
                   f"@keyframes o{i}{{0%{{opacity:0}}{pc(hit - .05)}{{opacity:1}}{pc(hit + .7)},100%{{opacity:0}}}}"
                   f".w{i}{{animation:w{i} {total:.2f}s linear infinite}}.o{i}{{animation:o{i} {total:.2f}s step-end infinite}}")
        crawl += f'<g class="h w{i}"><path class="wag" d="{bug}" transform="rotate({turn})"/></g>'
        low = gy - 34 < TOP + 18                                # no room above the ghost: speak below it
        boo += f'<text class="h o{i}" x="{min(max(gx - 28 * 1, 4), width - 60)}" y="{gy + 44 if low else gy - 30}">boo!</text>'
    marks = [0] + [b[0] for b in bugs] + [total]
    for i in range(len(marks) - 1):
        last = i == len(bugs)
        css.append(f"@keyframes s{i}{{0%{{opacity:{int(i == 0)}}}{pc(marks[i])}{{opacity:1}}{'100%' if last else pc(marks[i + 1])}{{opacity:{int(last)}}}}}.s{i}{{animation:s{i} {total:.2f}s step-end infinite}}")
        score += f'<text class="s{i}{"" if last else " h"}" x="{width}" y="24" text-anchor="end">bugs scared off {i:02d}</text>'

    lines = ("".join(f"M{i * GRID + .5} {TOP}v{rows * GRID + 1}" for i in range(cols + 1))
             + "".join(f"M0 {TOP + j * GRID + .5}h{width}" for j in range(rows + 1)))
    graph = "".join(f'<path d="{p}" fill="{theme["levels"][i]}"/>' for i, p in enumerate(paths) if p and i)
    ghost = "".join(f'<path d="{squares(GHOST, c, PIXEL, -26, -24)}" fill="{fill}"/>'
                    for c, fill in (("w", "#ffffff"), ("g", "#8d8e92"), ("k", theme["line"])))
    title = f"Ghost debugging: a pixel ghost floats over this contribution graph and scares off {len(bugs)} bugs before they reach the commits."
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img"><title>{title}</title>
<style>{FONT}text{{font:22px pix,monospace;white-space:pre;fill:{theme["ink"]}}}.h{{opacity:0}}.pos{{transform:translate({home[0]}px,{home[1]}px)}}.out{{stroke:{theme["paper"]};paint-order:stroke;stroke-linejoin:round}}@media (prefers-reduced-motion:no-preference){{{"".join(css)}}}</style>
<text y="24">ghost debugging</text>{score}
<path d="{lines}" stroke="{theme["grid"]}"/>{graph}
<g class="out" fill="{theme["ink"]}" stroke-width="3">{crawl}</g>
<g class="pos"><g class="bob"><g class="flip" shape-rendering="crispEdges">{ghost}</g></g></g>
<g class="out" stroke-width="6">{boo}</g></svg>'''


def main():
    weeks = from_csv(sys.argv[1]) if len(sys.argv) > 1 else from_github(os.environ["GITHUB_REPOSITORY_OWNER"], os.environ["GITHUB_TOKEN"])
    out = ROOT.parent / "board"
    out.mkdir(exist_ok=True)
    for name, theme in THEMES.items():
        svg = render(weeks[-53:], theme)
        (out / f"game-{name}.svg").write_text(svg)
        print(f"game-{name}", len(svg) // 1024, "KB,", sum(n for w in weeks for _, n, _ in w), "contributions")


if __name__ == "__main__":
    main()
