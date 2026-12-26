"""Record the demo videos: one continuous walk through the app each, with a visible cursor that keeps
moving, so they play smoothly and the presenter can pause them anywhere.

Runs against a local copy of the app on CSV storage, so the live database is not touched. The landing
page at the end is the local docs/index.html, so it shows the results of this version:
    STORAGE=csv streamlit run app.py --server.port 8612
    python scripts/record_demo.py            -> demo/demo.mp4: the whole app and the results (3-5 minutes)
    python scripts/record_demo.py short      -> demo/demo-short.mp4: one task, for the presentation (2 minutes)
Restore the demo data after each one with `git checkout data/`.
"""
import contextlib
import functools
import http.server
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

APP = "http://127.0.0.1:8612"
LANDING = "http://127.0.0.1:8613/"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo"
SIZE = {"width": 1280, "height": 760}
READ = 1.1           # scales every reading moment

# Headless Chromium draws no mouse pointer; this one follows the real mouse events.
CURSOR = """
window.addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.style.cssText = 'position:fixed;z-index:2147483647;pointer-events:none;width:18px;height:18px;' +
    'margin:-3px 0 0 -3px;border-radius:50%;background:rgba(10,204,255,.45);border:2px solid #0D222D;' +
    'transition:transform .12s;left:640px;top:380px';
  document.body.appendChild(c);
  addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
  addEventListener('mousedown', () => c.style.transform = 'scale(.6)', true);
  addEventListener('mouseup', () => c.style.transform = 'scale(1)', true);
});
"""

_pos = [SIZE["width"] / 2, SIZE["height"] / 2]


def move(page, x: float, y: float, steps: int = 22) -> None:
    """Glide the cursor to (x, y)."""
    x0, y0 = _pos
    for i in range(1, steps + 1):
        t = i / steps
        t = t * t * (3 - 2 * t)                 # ease in and out
        page.mouse.move(x0 + (x - x0) * t, y0 + (y - y0) * t)
        time.sleep(0.012)
    _pos[:] = [x, y]


def look(page, seconds: float = 1.6) -> None:
    """Time to read what is on screen, with the cursor drifting a little so nothing freezes."""
    x, y = _pos
    n = max(1, int(seconds * READ / 0.4))
    for i in range(n):
        move(page, x + (18 if i % 2 == 0 else -18), y + (8 if i % 2 == 0 else -6), steps=10)
        time.sleep(0.25)


def scroll(page, pixels: int) -> None:
    move(page, SIZE["width"] * 0.62, SIZE["height"] * 0.55, steps=12)
    steps = min(45, max(10, abs(pixels) // 20))      # a long way takes no longer than a second
    for _ in range(steps):
        page.mouse.wheel(0, pixels / steps)
        time.sleep(0.016)
    time.sleep(0.4)


def glide_click(page, locator, pause: float = 0.35) -> None:
    locator.wait_for(state="visible", timeout=60_000)
    locator.scroll_into_view_if_needed()
    box = locator.bounding_box()
    move(page, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    time.sleep(pause)
    locator.click()          # the real click; it waits until the element can take it
    time.sleep(0.6)


def click(page, name: str, exact: bool = False) -> None:
    glide_click(page, page.get_by_role("button", name=name, exact=exact).first)


def settle(page, seconds: float = 0.8) -> None:
    """Wait for Streamlit to finish rerunning."""
    with contextlib.suppress(Exception):
        page.locator('[data-testid="stStatusWidget"]').wait_for(state="hidden", timeout=90_000)
    time.sleep(seconds)


def answered(page) -> None:
    """Wait for the agent: the spinner appears under the question and goes when the answer is there."""
    spinner = page.get_by_text("עובד על זה...")
    with contextlib.suppress(Exception):
        spinner.first.wait_for(state="visible", timeout=5_000)
    spinner.first.wait_for(state="hidden", timeout=120_000)
    settle(page, 1)


def ask(page, text: str) -> None:
    """Type a request into the chat and wait for the agent's answer."""
    box = page.get_by_placeholder("כתבו בקשה לסוכן", exact=False)
    glide_click(page, box)
    box.type(text, delay=55)
    time.sleep(0.4)
    box.press("Enter")
    answered(page)
    scroll(page, 1200)


def employee_login(page) -> None:
    glide_click(page, page.get_by_role("tab", name="כניסת עובד"))
    glide_click(page, page.locator('[data-testid="stSelectbox"]').first)
    page.keyboard.type("דנה", delay=90)
    time.sleep(0.3)
    page.keyboard.press("Enter")
    time.sleep(0.5)
    pin = page.get_by_label("קוד כניסה")
    glide_click(page, pin)
    pin.type("1111", delay=120)
    click(page, "כניסה")
    settle(page)


def employee_x(page) -> None:
    """Before the schedule is out: Dana marks the shifts she cannot work."""
    page.goto(APP)
    page.get_by_role("tab", name="כניסת עובד").wait_for(timeout=60_000)
    look(page, 1.2)
    employee_login(page)
    look(page, 2)                              # the employee menu
    click(page, "בקשות לשבוע הבא")
    settle(page)
    look(page, 1.2)
    pills = page.locator('[data-testid="stButtonGroup"] button')
    for i in (1, 7, 14):                       # three X marks
        glide_click(page, pills.nth(i))
    look(page, 1)
    click(page, "הגשה")
    settle(page)
    look(page, 1.5)
    click(page, "חזרה לתפריט")
    settle(page)
    click(page, "יציאה")
    settle(page)


def manager_login(page) -> None:
    glide_click(page, page.get_by_role("tab", name="כניסת מנהל משמרות"))
    pin = page.get_by_label("קוד מנהל")
    glide_click(page, pin)
    pin.type("0000", delay=120)
    click(page, "כניסה")
    settle(page)


def build_and_publish(page, sick_call: str) -> None:
    """One task from start to end: build the week, find a replacement, approve and publish."""
    look(page, 2.4)                            # the week, the tiles, X's submitted
    scroll(page, 420)
    look(page, 1.2)

    click(page, "דנה לא זמינה ביום שלישי. תבנה את השבוע הבא.")
    answered(page)
    scroll(page, 1400)
    look(page, 1.6)                            # a proposal: nothing changes before the approval
    glide_click(page, page.get_by_text("כלי: solve_schedule").first)
    look(page, 2.2)                            # which tool, which arguments, what it returned
    glide_click(page, page.get_by_text("כלי: solve_schedule").first)
    click(page, "אישור השינוי")
    settle(page)
    scroll(page, -2400)
    look(page, 0.7)
    center(page, page.locator("table.board").first)
    look(page, 1.8)                            # the week the solver built
    scroll(page, 2400)

    ask(page, sick_call)
    look(page, 1.4)                            # two employees are named Yossi: it asks which one
    ask(page, "הראשון")
    look(page, 2.6)                            # who moved, the fewest changes
    click(page, "אישור השינוי")
    settle(page)
    click(page, "פרסום הסידור")
    settle(page)
    look(page, 1.4)                            # publishing asks once more
    click(page, "✅ אשר")
    settle(page)
    scroll(page, -3000)


def manager(page) -> None:
    manager_login(page)
    build_and_publish(page, "יוסי לא יכול ביום חמישי בבוקר, תסדר מחליף.")
    glide_click(page, page.get_by_role("tab", name="מפת גיבויים"))
    settle(page)
    look(page, 2.2)                            # published; how many could step in on each shift
    scroll(page, 3000)

    ask(page, "כמה שעות נוספות שילמנו בחודש שעבר?")
    look(page, 1.8)                            # a question the data cannot answer: it says so
    ask(page, "מי עובד מחר בלילה, ומי יכול להחליף?")
    look(page, 2.4)                            # "tomorrow" by the app's clock, with a table
    ask(page, "תבנה את השבוע של 27.12.")
    look(page, 3)                              # an infeasible week: which shift, whom to ask

    click(page, "בקשות שינוי")
    settle(page)
    look(page, 1.6)
    click(page, "מי יחליף?")
    settle(page)
    scroll(page, 300)
    look(page, 2)                              # the replacement, fewest changes
    click(page, "אישור ופרסום")
    settle(page)
    look(page, 1)

    click(page, "הוגנות לאורך זמן")
    settle(page)
    look(page, 1.6)
    scroll(page, 500)
    look(page, 1.2)
    click(page, "היסטוריה")
    settle(page)
    look(page, 1.6)
    scroll(page, 500)
    look(page, 1)
    click(page, "יציאה")
    settle(page)


def employee_after(page) -> None:
    """After publishing: Dana gets a notice, sees her shifts and asks to be let off one."""
    employee_login(page)
    look(page, 1.8)                            # the notice that the schedule is out, with her shifts
    click(page, "לוח משמרות")
    settle(page)
    look(page, 2)                              # her shifts are highlighted
    click(page, "חזרה לתפריט")
    settle(page)
    click(page, "היסטוריה")
    settle(page)
    look(page, 1.6)                            # her past weeks
    scroll(page, 500)
    look(page, 1.2)
    click(page, "חזרה לתפריט")
    settle(page)
    click(page, "בקשה לשינוי משמרת")
    settle(page)
    look(page, 1.2)
    reason = page.get_by_placeholder("למשל: תור לרופא")
    glide_click(page, reason)
    reason.type("אירוע משפחתי", delay=70)
    click(page, "שליחת בקשה למנהל")
    settle(page)
    look(page, 1.6)


@contextlib.contextmanager
def landing_page():
    """The local landing page, on LANDING."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 8613), functools.partial(Quiet, directory=ROOT / "docs"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield
    server.shutdown()


def center(page, locator) -> None:
    """Scroll until the element is in the middle of the screen."""
    box = locator.bounding_box()
    scroll(page, round(box["y"] + box["height"] / 2 - SIZE["height"] / 2))


def landing(page) -> None:
    page.route("**/eval/wilson.png", lambda route: route.fulfill(path=ROOT / "eval" / "wilson.png"))
    page.goto(LANDING + "#results", timeout=60_000)    # not "networkidle": the videos keep loading
    page.wait_for_function("document.fonts.status === 'loaded'")
    page.evaluate("document.querySelector('#results').scrollIntoView({behavior: 'instant'})")
    look(page, 4)                              # c/R and the Wilson interval
    center(page, page.locator("#results figure"))
    look(page, 3)
    center(page, page.locator("#lessons"))
    look(page, 12)                             # what we learned from working with AI: time to read it


def full(page) -> float:
    start = time.monotonic()
    employee_x(page)
    manager(page)
    employee_after(page)
    landing(page)
    return start


def short(page) -> float:
    """For the presentation: one task, from the request in the chat to the employee's screen. It starts
    at the manager's screen, after the login."""
    global READ
    READ = 1.6                                 # fewer stops, and someone speaks over them
    page.goto(APP)
    manager_login(page)
    start = time.monotonic()
    build_and_publish(page, "יוסי לא יכול ביום רביעי בבוקר, תסדר מחליף.")
    look(page, 1.4)                            # published
    scroll(page, 3000)
    ask(page, "תבנה את השבוע של 27.12.")
    look(page, 3)                              # an infeasible week: which shift, whom to ask
    click(page, "יציאה")
    settle(page)
    employee_login(page)
    look(page, 1.8)                            # the employee's notice that the schedule is out
    click(page, "לוח משמרות")
    settle(page)
    look(page, 2)                              # her shifts are highlighted
    return start


def main() -> None:
    flow, name = (short, "demo-short.mp4") if "short" in sys.argv[1:] else (full, "demo.mp4")
    OUT.mkdir(exist_ok=True)
    raw = OUT / "raw"
    shutil.rmtree(raw, ignore_errors=True)
    with sync_playwright() as p, landing_page():
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport=SIZE, record_video_dir=str(raw), record_video_size=SIZE,
                                  locale="he-IL")
        ctx.add_init_script(CURSOR)
        page = ctx.new_page()
        opened = time.monotonic()
        skip = flow(page) - opened             # what comes before the start is cut off
        ctx.close()
        browser.close()
    webm = next(raw.glob("*.webm"))
    mp4 = OUT / name
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-ss", f"{skip:.2f}", "-i", str(webm),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", "-movflags", "+faststart",
                    str(mp4)], check=True)
    print(mp4, f"{mp4.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    sys.exit(main())
