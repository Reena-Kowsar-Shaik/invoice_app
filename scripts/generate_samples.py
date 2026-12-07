"""Generate 6 realistic test invoices (PDFs and degraded PNG scans) into public/samples/."""

from pathlib import Path
import random
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

OUT_DIR = Path(__file__).resolve().parent.parent / "samples"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def draw_pdf_invoice(
    filename: str,
    vendor_name: str,
    vendor_addr: list[str],
    vat_no: str,
    inv_no: str,
    po_no: str,
    inv_date: str,
    due_date: str,
    items: list[tuple[str, str, str, str]],
    subtotal: str,
    vat_label: str,
    vat_amt: str,
    total: str,
    footer_note: str = "",
    accent=colors.HexColor("#1e3a5f"),
):
    path = OUT_DIR / filename
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4

    # Header bar
    c.setFillColor(accent)
    c.rect(0, height - 32 * mm, width, 32 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(18 * mm, height - 16 * mm, vendor_name)
    c.setFont("Helvetica", 9.5)
    c.drawString(18 * mm, height - 23 * mm, " | ".join(vendor_addr))
    if vat_no:
        c.drawRightString(width - 18 * mm, height - 16 * mm, f"VAT Reg: {vat_no}")
    c.setFont("Helvetica-Bold", 13)
    c.drawRightString(width - 18 * mm, height - 24 * mm, "TAX INVOICE")

    # Bill To & Invoice Metadata
    y = height - 48 * mm
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(18 * mm, y, "BILL TO:")
    c.setFont("Helvetica", 10)
    c.drawString(18 * mm, y - 5 * mm, "Westbrook Borough Council")
    c.drawString(18 * mm, y - 10 * mm, "Accounts Payable, Civic Centre")
    c.drawString(18 * mm, y - 15 * mm, "Market Square, WB1 4AA")

    meta_x = 122 * mm
    meta_rows = [
        ("Invoice Number:", inv_no),
        ("Purchase Order:", po_no or "—"),
        ("Invoice Date:", inv_date),
        ("Payment Due:", due_date),
    ]
    for idx, (label, val) in enumerate(meta_rows):
        row_y = y - idx * 5.5 * mm
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(meta_x, row_y, label)
        c.setFont("Helvetica", 9.5)
        c.drawRightString(width - 18 * mm, row_y, val)

    # Line items table header
    table_y = y - 30 * mm
    c.setFillColor(colors.HexColor("#eef2f6"))
    c.rect(18 * mm, table_y - 2 * mm, width - 36 * mm, 8 * mm, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#1e293b"))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(20 * mm, table_y + 0.5 * mm, "Description")
    c.drawRightString(125 * mm, table_y + 0.5 * mm, "Qty")
    c.drawRightString(155 * mm, table_y + 0.5 * mm, "Unit Price")
    c.drawRightString(width - 20 * mm, table_y + 0.5 * mm, "Amount")

    row_y = table_y - 9 * mm
    c.setFont("Helvetica", 9.5)
    for desc, qty, unit_p, amt in items:
        c.setFillColor(colors.black)
        c.drawString(20 * mm, row_y, desc)
        c.drawRightString(125 * mm, row_y, qty)
        c.drawRightString(155 * mm, row_y, unit_p)
        c.drawRightString(width - 20 * mm, row_y, amt)
        c.setStrokeColor(colors.HexColor("#e2e8f0"))
        c.line(18 * mm, row_y - 3 * mm, width - 18 * mm, row_y - 3 * mm)
        row_y -= 9 * mm

    # Totals block
    tot_y = row_y - 6 * mm
    c.setFont("Helvetica", 10)
    c.drawString(130 * mm, tot_y, "Subtotal")
    c.drawRightString(width - 20 * mm, tot_y, subtotal)

    c.drawString(130 * mm, tot_y - 6 * mm, vat_label)
    c.drawRightString(width - 20 * mm, tot_y - 6 * mm, vat_amt)

    c.setStrokeColor(accent)
    c.setLineWidth(1.2)
    c.line(130 * mm, tot_y - 10 * mm, width - 18 * mm, tot_y - 10 * mm)

    c.setFont("Helvetica-Bold", 12)
    c.drawString(130 * mm, tot_y - 16 * mm, "TOTAL DUE")
    c.drawRightString(width - 20 * mm, tot_y - 16 * mm, total)

    if footer_note:
        c.setFillColor(colors.HexColor("#475569"))
        c.setFont("Helvetica-Oblique", 9)
        c.drawString(18 * mm, 28 * mm, footer_note)

    c.setFillColor(colors.HexColor("#64748b"))
    c.setFont("Helvetica", 8.5)
    c.drawString(18 * mm, 18 * mm, "BACS: Sort Code 20-44-11 | Acc: 88392014 | Terms: Net 30 Days")
    c.save()


def get_font(size: int, bold: bool = False):
    candidates = [
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf",
        "C:/Windows/Fonts/courbd.ttf" if bold else "C:/Windows/Fonts/cour.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def make_messy_plumbing_scan():
    w, h = 1240, 1754
    img = Image.new("RGB", (w, h), (247, 244, 236))
    d = ImageDraw.Draw(img)

    f_title = get_font(38, bold=True)
    f_head = get_font(24, bold=True)
    f_body = get_font(22, bold=False)
    f_small = get_font(18, bold=False)

    d.rectangle([60, 60, w - 60, 210], outline=(60, 60, 60), width=3)
    d.text((85, 85), "SEVERN VALLEY PLUMBING & HEATING", fill=(35, 35, 35), font=f_title)
    d.text((85, 145), "Unit 4, Old Foundry Yard, Worcester WR1 2QN  |  Tel: 01905 555 219", fill=(70, 70, 70), font=f_small)

    d.text((80, 260), "TO: Westbrook Borough Council", fill=(40, 40, 40), font=f_head)
    d.text((80, 298), "Civic Centre, Accounts Dept", fill=(55, 55, 55), font=f_body)

    d.text((740, 260), "INVOICE NO:  SVP-9041", fill=(30, 30, 30), font=f_head)
    d.text((740, 300), "DATE:  29/11/2026", fill=(45, 45, 45), font=f_body)
    d.text((740, 338), "DUE:   13/12/2026", fill=(45, 45, 45), font=f_body)
    d.text((740, 376), "PO REF:  (Emergency - verbal)", fill=(90, 90, 90), font=f_body)

    # Table
    y = 470
    d.line([70, y, w - 70, y], fill=(50, 50, 50), width=3)
    d.text((80, y + 14), "WORK CARRIED OUT", fill=(30, 30, 30), font=f_head)
    d.text((730, y + 14), "QTY", fill=(30, 30, 30), font=f_head)
    d.text((870, y + 14), "RATE", fill=(30, 30, 30), font=f_head)
    d.text((1040, y + 14), "TOTAL", fill=(30, 30, 30), font=f_head)
    d.line([70, y + 54, w - 70, y + 54], fill=(50, 50, 50), width=2)

    rows = [
        ("Emergency Boiler Valve Replacement - Town Hall", "1", "£420.00", "£420.00"),
        ("Copper Pipe Fittings & Seals", "3", "£28.50", "£85.50"),
        ("Out-of-hours Callout Fee", "1", "£95.00", "£95.00"),
    ]
    ry = y + 80
    for desc, q, r, t in rows:
        d.text((80, ry), desc, fill=(45, 45, 45), font=f_body)
        d.text((745, ry), q, fill=(45, 45, 45), font=f_body)
        d.text((865, ry), r, fill=(45, 45, 45), font=f_body)
        d.text((1035, ry), t, fill=(45, 45, 45), font=f_body)
        ry += 62

    d.line([70, ry + 20, w - 70, ry + 20], fill=(80, 80, 80), width=2)
    d.text((820, ry + 50), "SUBTOTAL:", fill=(45, 45, 45), font=f_body)
    d.text((1035, ry + 50), "£600.50", fill=(45, 45, 45), font=f_body)
    d.text((820, ry + 90), "VAT (20%):", fill=(45, 45, 45), font=f_body)
    d.text((1035, ry + 90), "£120.10", fill=(45, 45, 45), font=f_body)
    d.text((820, ry + 140), "TOTAL DUE:", fill=(20, 20, 20), font=f_head)
    d.text((1035, ry + 140), "£720.60", fill=(20, 20, 20), font=f_head)

    # Stamp & smudge artifacts
    d.rectangle([120, 1020, 410, 1110], outline=(170, 45, 45), width=4)
    d.text((148, 1046), "SCANNED COPY", fill=(170, 45, 45), font=f_head)
    # Smudge near invoice number '0' and '£85.50'
    d.ellipse([930, 255, 975, 290], fill=(215, 208, 196))
    d.text((927, 260), "04", fill=(95, 92, 88), font=f_head)
    d.ellipse([1045, 608, 1115, 642], fill=(225, 218, 206))
    d.text((1035, 612), "£85.50", fill=(105, 100, 95), font=f_body)

    # Coffee ring stain
    d.ellipse([240, 1220, 480, 1460], outline=(198, 174, 142), width=6)

    # Scanner speckle noise & slight blur & rotation
    rng = random.Random(42)
    px = img.load()
    for _ in range(9000):
        x = rng.randint(0, w - 1)
        yy = rng.randint(0, h - 1)
        tone = rng.randint(120, 210)
        px[x, yy] = (tone, tone - 3, tone - 8)

    img = img.filter(ImageFilter.GaussianBlur(radius=0.85))
    img = img.rotate(2.6, expand=False, fillcolor=(236, 232, 224))
    img.save(OUT_DIR / "03_messy_scan_plumbing.png")


def make_ambiguous_date_catering_scan():
    w, h = 1240, 1650
    img = Image.new("RGB", (w, h), (252, 252, 250))
    d = ImageDraw.Draw(img)

    f_title = get_font(36, bold=True)
    f_head = get_font(23, bold=True)
    f_body = get_font(21, bold=False)

    d.rectangle([0, 0, w, 170], fill=(32, 78, 74))
    d.text((70, 48), "Harbourview Civic Catering Co.", fill=(255, 255, 255), font=f_title)
    d.text((70, 108), "Pier Road Kitchens  |  hello@harbourcatering.example", fill=(215, 238, 235), font=f_body)

    d.text((70, 225), "Bill To: Westbrook Borough Council", fill=(30, 30, 30), font=f_head)
    d.text((70, 265), "PO Number: PO-CC-8805", fill=(50, 50, 50), font=f_body)

    d.text((760, 225), "Invoice #: HCC-774", fill=(30, 30, 30), font=f_head)
    d.text((760, 265), "Date: 04/05/2026", fill=(50, 50, 50), font=f_body)
    d.text((760, 302), "Due Date: 04/19/2026", fill=(50, 50, 50), font=f_body)

    y = 400
    d.rectangle([70, y, w - 70, y + 48], fill=(235, 242, 241))
    d.text((85, y + 11), "Item Description", fill=(25, 45, 42), font=f_head)
    d.text((750, y + 11), "Qty", fill=(25, 45, 42), font=f_head)
    d.text((880, y + 11), "Unit", fill=(25, 45, 42), font=f_head)
    d.text((1040, y + 11), "Amount", fill=(25, 45, 42), font=f_head)

    rows = [
        ("Planning Committee Buffet Lunch (24 delegates)", "24", "£14.50", "£348.00"),
        ("Tea, Coffee & Flask Service", "1", "£45.00", "£45.00"),
    ]
    ry = y + 72
    for desc, q, u, a in rows:
        d.text((85, ry), desc, fill=(40, 40, 40), font=f_body)
        d.text((758, ry), q, fill=(40, 40, 40), font=f_body)
        d.text((875, ry), u, fill=(40, 40, 40), font=f_body)
        d.text((1040, ry), a, fill=(40, 40, 40), font=f_body)
        ry += 56

    d.line([780, ry + 30, w - 70, ry + 30], fill=(32, 78, 74), width=3)
    d.text((780, ry + 55), "Subtotal:", fill=(40, 40, 40), font=f_body)
    d.text((1040, ry + 55), "£393.00", fill=(40, 40, 40), font=f_body)
    d.text((780, ry + 95), "VAT / Tax:", fill=(40, 40, 40), font=f_body)
    d.text((1040, ry + 95), "£0.00", fill=(40, 40, 40), font=f_body)
    d.text((780, ry + 145), "Total Due:", fill=(20, 20, 20), font=f_head)
    d.text((1040, ry + 145), "£393.00", fill=(20, 20, 20), font=f_head)

    d.text((70, 980), "Note: Payment terms 14 days from invoice date.", fill=(90, 90, 90), font=f_body)
    img = img.rotate(-1.2, expand=False, fillcolor=(244, 244, 242))
    img.save(OUT_DIR / "05_ambiguous_date_catering.png")


def main():
    draw_pdf_invoice(
        filename="01_clean_it_services.pdf",
        vendor_name="Apex Civic IT Solutions Ltd",
        vendor_addr=["14 Station Approach", "Birmingham B2 4QA"],
        vat_no="GB 448 2910 33",
        inv_no="INV-2026-1092",
        po_no="PO-CC-8821",
        inv_date="2026-12-01",
        due_date="2026-12-31",
        items=[
            ("Annual Firewall Support & Monitoring", "1", "£850.00", "£850.00"),
            ("Council Chamber AV Maintenance (Nov 2026)", "4", "£95.00", "£380.00"),
            ("Replacement Cat6 Patch Cables (Box of 20)", "2", "£45.00", "£90.00"),
        ],
        subtotal="£1,320.00",
        vat_label="VAT (20%)",
        vat_amt="£264.00",
        total="£1,584.00",
    )

    draw_pdf_invoice(
        filename="02_duplicate_grounds_maintenance.pdf",
        vendor_name="GreenLeaf Grounds Maintenance Ltd",
        vendor_addr=["7 Oakwood Industrial Estate", "Derby DE21 4RT"],
        vat_no="GB 319 8842 10",
        inv_no="INV 2026/0418",
        po_no="PO-CC-7904",
        inv_date="2026-11-14",
        due_date="2026-12-14",
        items=[
            ("Civic Park Autumn Leaf Clearance (Zone A & B)", "1", "£980.00", "£980.00"),
            ("Hedge Trimming - Memorial Gardens", "1", "£228.33", "£228.33"),
        ],
        subtotal="£1,208.33",
        vat_label="VAT (20%)",
        vat_amt="£241.67",
        total="£1,450.00",
        footer_note="RE-ISSUED COPY FOR ACCOUNTS — PLEASE REMIT IF OUTSTANDING",
        accent=colors.HexColor("#1f5c3a"),
    )

    make_messy_plumbing_scan()

    draw_pdf_invoice(
        filename="04_math_error_stationery.pdf",
        vendor_name="Midlands Office & Print Supplies",
        vendor_addr=["22 Fleet Street", "Nottingham NG1 6BX"],
        vat_no="GB 772 1054 88",
        inv_no="MOP-2026-3317",
        po_no="PO-CC-8790",
        inv_date="2026-12-02",
        due_date="2027-01-01",
        items=[
            ("A4 Recycled Copier Paper (80gsm, 5-ream box)", "20", "£18.50", "£370.00"),
            ("Laser Toner Cartridges - Black (HP 58A)", "3", "£90.00", "£270.00"),
        ],
        subtotal="£640.00",
        vat_label="VAT (20%)",
        vat_amt="£128.00",
        total="£818.00",  # Deliberate £50 arithmetic discrepancy (should be £768.00)
        accent=colors.HexColor("#7c2d12"),
    )

    make_ambiguous_date_catering_scan()

    draw_pdf_invoice(
        filename="06_discount_rounding_facilities.pdf",
        vendor_name="Thames Cleaning & Facilities Group",
        vendor_addr=["88 Riverside Way", "Reading RG1 8EQ"],
        vat_no="GB 901 3341 22",
        inv_no="TCF-2026-5502",
        po_no="PO-CC-8830",
        inv_date="2026-12-03",
        due_date="2027-01-02",
        items=[
            ("Monthly Library & Annex Deep Clean", "1", "£1,100.00", "£1,100.00"),
            ("Eco-Sanitizer Refill Drums (25L)", "3", "£33.33", "£99.99"),
            ("Public Sector Framework Discount (5%)", "1", "-£60.00", "-£60.00"),
        ],
        subtotal="£1,139.99",
        vat_label="VAT (20%)",
        vat_amt="£228.00",
        total="£1,367.99",
        accent=colors.HexColor("#312e81"),
    )

    print(f"Generated 6 sample invoices in {OUT_DIR}")


if __name__ == "__main__":
    main()
