"""Record the demo video: a scripted walk through the app, with pauses where the presenter talks.

Runs against a local copy of the app on CSV storage, so the live database is not touched:
    STORAGE=csv streamlit run app.py --server.port 8612
    python scripts/record_demo.py            -> demo/demo.mp4
Restore the demo data afterwards with `git checkout data/`.
"""
import contextlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

APP = "http://127.0.0.1:8612"
LANDING = "https://eli39603.github.io/shift-agent/"
OUT = Path(__file__).resolve().parent.parent / "demo"
SIZE = {"width": 1280, "height": 760}


def talk(seconds: float) -> None:
    """A pause where the presenter speaks over the video."""
    time.sleep(seconds)


def scroll(page, pixels: int, steps: int = 12) -> None:
    page.mouse.move(SIZE["width"] / 2, SIZE["height"] / 2)
    for _ in range(steps):
        page.mouse.wheel(0, pixels / steps)
        time.sleep(0.06)
    time.sleep(0.5)


def button(page, name: str, exact: bool = False):
    return page.get_by_role("button", name=name, exact=exact).first


def click(page, name: str, exact: bool = False, timeout: float = 30_000) -> None:
    b = button(page, name, exact)
    b.wait_for(state="visible", timeout=timeout)
    b.scroll_into_view_if_needed()
    time.sleep(0.4)
    b.click()
    time.sleep(1.2)


def settle(page, seconds: float = 1.5) -> None:
    """Wait for Streamlit to finish rerunning."""
    with contextlib.suppress(Exception):
        page.locator('[data-testid="stStatusWidget"]').wait_for(state="hidden", timeout=60_000)
    time.sleep(seconds)


def manager(page) -> None:
    page.goto(APP)
    page.get_by_role("tab", name="כניסת מנהל משמרות").wait_for(timeout=60_000)
    talk(3)
    page.get_by_role("tab", name="כניסת מנהל משמרות").click()
    time.sleep(0.8)
    page.get_by_label("קוד מנהל").fill("0000")
    time.sleep(0.6)
    click(page, "כניסה")
    settle(page)
    talk(7)                                    # the week, the tiles, X's submitted

    scroll(page, 450)
    talk(5)                                    # the schedule grid and the rule check
    scroll(page, 500)
    talk(3)                                    # example questions

    click(page, "דנה לא זמינה ביום שלישי. תבנה את השבוע הבא.")
    button(page, "אישור השינוי").wait_for(state="visible", timeout=120_000)
    settle(page)
    scroll(page, 600)
    talk(6)                                    # the agent's answer and the proposal

    step = page.get_by_text("כלי: solve_schedule").first
    step.scroll_into_view_if_needed()
    time.sleep(0.5)
    step.click()
    time.sleep(1)
    talk(8)                                    # which tool, which arguments, what it returned
    step.click()
    time.sleep(0.6)

    click(page, "אישור השינוי")
    settle(page)
    talk(4)                                    # nothing changed before the manager approved

    click(page, "פרסום הסידור")
    settle(page, 1)
    scroll(page, 900)
    talk(5)                                    # publishing asks once more
    click(page, "✅ אשר")
    settle(page)
    scroll(page, 900)
    talk(5)

    q = "כמה שעות נוספות שילמנו בחודש שעבר?"
    box = page.get_by_placeholder("כתבו בקשה לסוכן", exact=False)
    box.click()
    box.type(q, delay=45)
    box.press("Enter")
    time.sleep(3)
    settle(page, 2)
    scroll(page, 900)
    talk(6)                                    # a question the data cannot answer: it says so

    click(page, "בקשות שינוי")
    settle(page)
    talk(5)                                    # an employee's change request
    click(page, "מי יחליף?")
    settle(page)
    scroll(page, 300)
    talk(7)                                    # the solver finds the replacement, fewest changes
    click(page, "אישור ופרסום")
    settle(page)
    talk(3)

    click(page, "היסטוריה")
    settle(page)
    talk(5)
    click(page, "יציאה")
    settle(page)


def employee_login(page) -> None:
    page.get_by_role("tab", name="כניסת עובד").wait_for(timeout=60_000)
    page.get_by_role("tab", name="כניסת עובד").click()
    time.sleep(0.8)
    page.locator('[data-testid="stSelectbox"]').first.click()
    time.sleep(0.6)
    page.keyboard.type("דנה", delay=80)
    page.keyboard.press("Enter")
    time.sleep(0.6)
    page.get_by_label("קוד כניסה").fill("1111")
    time.sleep(0.5)
    click(page, "כניסה")
    settle(page)


def employee_x(page) -> None:
    """Before the schedule is out: Dana marks the shifts she cannot work."""
    page.goto(APP)
    employee_login(page)
    talk(6)                                    # the employee menu, on the phone too

    click(page, "בקשות לשבוע הבא")
    settle(page)
    talk(3)
    pills = page.locator('[data-testid="stButtonGroup"] button')
    for i in (1, 7, 14):                       # three X marks
        pills.nth(i).scroll_into_view_if_needed()
        pills.nth(i).click()
        time.sleep(0.7)
    talk(3)
    click(page, "הגשה")
    settle(page)
    talk(4)
    click(page, "חזרה לתפריט")
    settle(page, 1)
    click(page, "יציאה")
    settle(page)


def employee_after(page) -> None:
    """After publishing: Dana sees her shifts and asks to be let off one."""
    page.goto(APP)
    employee_login(page)
    click(page, "לוח משמרות")
    settle(page)
    talk(5)                                    # her shifts are highlighted
    click(page, "חזרה לתפריט")
    settle(page, 1)

    click(page, "בקשה לשינוי משמרת")
    settle(page)
    talk(4)                                    # until two days before the shift
    reason = page.get_by_placeholder("למשל: תור לרופא")
    reason.click()
    reason.type("אירוע משפחתי", delay=60)
    time.sleep(0.5)
    click(page, "שליחת בקשה למנהל")
    settle(page)
    talk(5)


def landing(page, results: bool) -> None:
    page.goto(LANDING + ("#results" if results else ""))
    page.wait_for_load_state("networkidle")
    talk(5)
    if results:
        scroll(page, 500, steps=20)
        talk(8)                                # the number: c/R and the Wilson interval
        scroll(page, 600, steps=20)
        talk(8)                                # one lesson from working with AI


def main() -> None:
    OUT.mkdir(exist_ok=True)
    raw = OUT / "raw"
    shutil.rmtree(raw, ignore_errors=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport=SIZE, record_video_dir=str(raw), record_video_size=SIZE,
                                  locale="he-IL")
        page = ctx.new_page()
        landing(page, results=False)
        employee_x(page)
        manager(page)
        employee_after(page)
        landing(page, results=True)
        ctx.close()
        browser.close()
    webm = next(raw.glob("*.webm"))
    mp4 = OUT / "demo.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(webm),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "23", "-movflags", "+faststart",
                    str(mp4)], check=True)
    print(mp4, f"{mp4.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    sys.exit(main())
