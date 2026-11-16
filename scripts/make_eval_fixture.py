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


if __name__ == "__main__":
    build(Path("evaluation/fixtures/northstar_handbook.pdf"))
