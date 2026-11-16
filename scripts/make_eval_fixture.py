"""Generate evaluation/fixtures/northstar_handbook.pdf: a fictional six-page handbook.

Every page mixes one set of target facts with distractor text and numbers, so
retrieval and reranking have to pick the right passage. Run inside the API image:

    docker run --rm -v "${PWD}:/src" -w /src little-agent-lab-api python scripts/make_eval_fixture.py
"""

from pathlib import Path

import pymupdf

PAGES = [
    ("Northstar Design Studio - Employee Handbook",
     "This handbook is policy document HB-2026-07, effective March 1, 2026. It applies to every employee "
     "of Northstar Design Studio in the Portland and Denver offices. The studio was founded in 2014 and "
     "employs designers, engineers and producers. Earlier editions of the handbook, including HB-2024-02, "
     "are withdrawn. Questions about this handbook go to the people operations team. "
     "This document is fictional and exists only to test document question answering. "
     "The studio values clear communication, careful craft and respect for clients. Teams meet every "
     "Monday at 9:30 for a short planning session, and project retrospectives happen after each delivery. "
     "Visitors must sign in at reception on the third floor. The Portland office has 48 desks and the "
     "Denver office has 22 desks. Office plants are watered by the facilities team on Thursdays."),
    ("Time off and leave",
     "Full-time employees receive 22 days of paid annual leave per calendar year. Up to 5 unused days can be "
     "carried over into the next year, but carried-over days must be used by March 31 or they expire. "
     "Sick leave is 10 days per year and does not carry over. Parental leave is 16 weeks at full pay for "
     "any new parent. Public holidays follow the local office calendar. "
     "Leave requests of more than 3 consecutive days should be submitted two weeks in advance through the "
     "scheduling tool. The studio closes for 4 days between December 26 and December 29, which do not "
     "count against annual leave. Jury duty and bereavement leave are granted as needed. Volunteer days: "
     "each employee may take 2 paid volunteer days per year for community work."),
    ("Travel and expenses",
     "The daily per diem for meals is 65 dollars for domestic travel and 90 dollars for international travel. "
     "Receipts are required for any single expense over 25 dollars. Expense claims are submitted on form "
     "EXP-14 within 30 days of the trip. Personal car use is reimbursed at 0.67 dollars per mile. "
     "Economy class is standard for flights under 6 hours; premium economy may be booked for longer flights "
     "with manager approval. Hotels should be booked through the travel desk, with a nightly limit of 220 "
     "dollars in most cities and 310 dollars in high-cost cities. Lost receipts can be replaced by a signed "
     "statement on form EXP-9. Alcohol and entertainment are not reimbursed unless a client is present."),
    ("Remote and hybrid work",
     "Employees may work remotely up to three days per week. Core collaboration hours are 10am to 3pm "
     "Pacific time, when everyone should be reachable. New employees receive a one-time home office stipend "
     "of 500 dollars for a desk, chair or monitor. Company equipment, including laptops and monitors, must be "
     "returned within 14 days of an employee's last working day. "
     "Internet costs are reimbursed up to 40 dollars per month. Coworking spaces may be used when travelling, "
     "up to 12 days per year. Video calls should use a neutral background when clients attend. The studio "
     "provides a 27-inch monitor on request; standing desks are available in both offices."),
    ("Information security",
     "All accounts must use multi-factor authentication. Passwords must be at least 14 characters long and "
     "must not be reused across services. Laptops are encrypted with BitLocker. A lost or stolen laptop must "
     "be reported to the security desk at extension 4410 within 24 hours. "
     "Client files may only be stored in the approved project drive, never on personal devices. Phishing "
     "emails should be forwarded to the security desk without clicking any links. Software is installed only "
     "from the internal catalog of 180 approved tools. Security training is completed every 12 months, and "
     "visitors may not connect to the internal network."),
    ("Performance and pay",
     "Performance reviews are held twice a year, in June and December. Each review uses a rating scale from 1 "
     "to 5, and salary increases take effect on January 1. Promotions are reviewed by a panel of three senior "
     "staff. "
     "Employees set three goals per review cycle with their manager. Peer feedback is collected from up to 4 "
     "colleagues. The annual profit-sharing bonus, when paid, is distributed in February. Training budgets are "
     "1,200 dollars per person per year for courses, books and conferences."),
]


def build(path: Path) -> None:
    doc = pymupdf.open()
    for title, body in PAGES:
        page = doc.new_page(width=595, height=842)
        page.insert_textbox(pymupdf.Rect(56, 56, 539, 110), title, fontsize=16, fontname="helv")
        page.insert_textbox(pymupdf.Rect(56, 110, 539, 800), body, fontsize=10.5, fontname="helv", lineheight=1.5)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    print(f"Wrote {path} ({len(PAGES)} pages)")


QUARTERS = [("Q1", 120), ("Q2", 150), ("Q3", 90), ("Q4", 210)]


def bar_chart_png() -> bytes:
    """A raster bar chart. Its values exist only as pixels, not as PDF text."""
    import io

    from PIL import Image, ImageDraw, ImageFont

    width, height = 900, 560
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    title_font = ImageFont.load_default(size=30)
    font = ImageFont.load_default(size=24)
    draw.text((40, 20), "Quarterly revenue 2026 (thousand USD)", fill="black", font=title_font)
    base, top, left = 480, 90, 90
    draw.line((left, top, left, base), fill="black", width=3)
    draw.line((left, base, width - 40, base), fill="black", width=3)
    scale = (base - top) / 240
    for i, (quarter, value) in enumerate(QUARTERS):
        x0 = left + 50 + i * 190
        y0 = base - value * scale
        draw.rectangle((x0, y0, x0 + 110, base), fill=(76, 128, 70))
        draw.text((x0 + 30, y0 - 34), str(value), fill="black", font=font)
        draw.text((x0 + 35, base + 12), quarter, fill="black", font=font)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def logo_png() -> bytes:
    """A small logo that should be skipped as decorative."""
    import io

    from PIL import Image, ImageDraw

    image = Image.new("RGB", (64, 64), (24, 62, 55))
    ImageDraw.Draw(image).ellipse((14, 14, 50, 50), fill=(201, 243, 106))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def build_chart_report(path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(500, 30, 540, 70), stream=logo_png())
    page.insert_textbox(pymupdf.Rect(56, 56, 480, 110), "Northstar Design Studio - 2026 Revenue Review",
                        fontsize=16, fontname="helv")
    page.insert_textbox(pymupdf.Rect(56, 110, 539, 200),
                        "This fictional report reviews studio revenue for 2026. The chart below shows revenue "
                        "for each quarter. Values are only shown in the chart.", fontsize=10.5, fontname="helv")
    page.insert_image(pymupdf.Rect(56, 210, 539, 510), stream=bar_chart_png())

    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(500, 30, 540, 70), stream=logo_png())  # same logo again: deduplicated
    page.insert_textbox(pymupdf.Rect(56, 56, 539, 110), "Studio headcount", fontsize=16, fontname="helv")
    # A chart drawn with vector paths rather than embedded as an image.
    shape = page.new_shape()
    left, base = 90, 460
    shape.draw_line((left, 160), (left, base))
    shape.draw_line((left, base), (520, base))
    for i in range(1, 6):
        shape.draw_line((left - 5, base - i * 55), (left, base - i * 55))
    for i, people in enumerate([18, 22, 27, 34, 41]):
        x = left + 40 + i * 80
        shape.draw_rect(pymupdf.Rect(x, base - people * 6, x + 45, base))
    shape.finish(color=(0, 0, 0), fill=(0.3, 0.5, 0.27))
    shape.commit()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    print(f"Wrote {path} (2 pages, raster chart, vector chart, repeated logo)")


if __name__ == "__main__":
    build(Path("evaluation/fixtures/northstar_handbook.pdf"))
    build_chart_report(Path("evaluation/fixtures/revenue_charts.pdf"))
