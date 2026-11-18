"""
4-Page OSM Product Showcase PPTX Generator
Page 1 & 2: Desktop App (OSM Scanner Studio) — 2 pages
Page 3 & 4: Web Application (OSM Web Portal) — 2 pages
Uses REAL screenshots from s:/osmtest/screenshots/final/
"""

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import io, math
from pathlib import Path

# ─── Paths ────────────────────────────────────────────────────────────────────
SHOT_DIR  = Path("s:/osmtest/screenshots/final")
ORIG_DIR  = Path("s:/osmtest/screenshots")
OUT_PATH  = Path("s:/osmtest/OSM_4Page_Showcase.pptx")

# ─── Colors ───────────────────────────────────────────────────────────────────
NAVY       = RGBColor(0x0A, 0x1A, 0x3A)
BLUE       = RGBColor(0x00, 0x4E, 0xAD)
STEEL      = RGBColor(0x1A, 0x5C, 0x96)
DARK_BLUE  = RGBColor(0x07, 0x14, 0x30)
WHITE      = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT_GRAY = RGBColor(0xF0, 0xF4, 0xF9)
MID_GRAY   = RGBColor(0xCB, 0xD5, 0xE1)
DARK_TEXT  = RGBColor(0x0D, 0x1B, 0x2A)
GOLD       = RGBColor(0xE8, 0xA0, 0x00)
TEAL       = RGBColor(0x00, 0x7A, 0x6E)
TEAL_LT    = RGBColor(0x00, 0x9E, 0x93)
CYAN       = RGBColor(0x00, 0xBF, 0xFF)
SUCCESS    = RGBColor(0x00, 0x96, 0x64)
WARN       = RGBColor(0xE8, 0xA0, 0x00)
ERROR_RED  = RGBColor(0xCC, 0x30, 0x30)

# ─── Slide Size (A4 Landscape: 13.33" x 7.5") ─────────────────────────────────
W = Inches(13.33)
H = Inches(7.5)

# ─── Helper: solid fill ───────────────────────────────────────────────────────
def sf(shape, color):
    shape.fill.solid()
    shape.fill.fore_color.rgb = color

def nf(shape):
    shape.fill.background()

def nl(shape):
    shape.line.fill.background()

def rect(slide, x, y, w, h, fill=None, line=None, lw=None):
    s = slide.shapes.add_shape(1, x, y, w, h)
    if fill: sf(s, fill)
    else: nf(s)
    if line:
        s.line.color.rgb = line
        if lw: s.line.width = lw
    else: nl(s)
    return s

def rrect(slide, x, y, w, h, fill=None):
    s = slide.shapes.add_shape(5, x, y, w, h)
    if fill: sf(s, fill)
    else: nf(s)
    nl(s)
    return s

def txb(slide, x, y, w, h, text, size=11, bold=False, color=WHITE,
        align=PP_ALIGN.LEFT, italic=False, wrap=True, font="Calibri"):
    t = slide.shapes.add_textbox(x, y, w, h)
    tf = t.text_frame
    tf.word_wrap = wrap
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    r.font.name = font
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    return t

def add_pic(slide, path, x, y, w, h):
    if isinstance(path, Image.Image):
        buf = io.BytesIO()
        path.save(buf, format='PNG')
        buf.seek(0)
        slide.shapes.add_picture(buf, x, y, w, h)
    else:
        slide.shapes.add_picture(str(path), x, y, w, h)

def divider(slide, y, color=BLUE, frac=0.9):
    lm = int(W * (1-frac)/2)
    lw = int(W * frac)
    r = rect(slide, lm, y, lw, Inches(0.008), fill=color)

def header(slide, title, subtitle, page_n, page_total, accent_color=BLUE, badge_color=GOLD):
    """Standard branded header for all 4 pages"""
    # Gradient header background
    rect(slide, 0, 0, W, Inches(1.3), fill=STEEL)
    # Top accent strip
    rect(slide, 0, 0, W, Inches(0.055), fill=accent_color)
    # Logo circle
    s = slide.shapes.add_shape(9, Inches(0.14), Inches(0.08), Inches(0.9), Inches(0.9))
    sf(s, accent_color); nl(s)
    txb(slide, Inches(0.14), Inches(0.08), Inches(0.9), Inches(0.9),
        "OSM", size=13, bold=True, align=PP_ALIGN.CENTER)
    # Brand text
    txb(slide, Inches(1.14), Inches(0.08), Inches(3.5), Inches(0.45),
        "OSM SUITE", size=18, bold=True, color=WHITE, font="Calibri")
    txb(slide, Inches(1.14), Inches(0.52), Inches(4.5), Inches(0.35),
        "On-Screen Marking & Examination Technology Platform",
        size=8.5, color=RGBColor(0xAA,0xCC,0xFF))
    # Center heading
    txb(slide, Inches(0.3), Inches(0.1), Inches(8.7), Inches(0.56),
        title, size=24, bold=True, color=WHITE, align=PP_ALIGN.CENTER, font="Calibri")
    txb(slide, Inches(0.3), Inches(0.68), Inches(8.7), Inches(0.38),
        subtitle, size=10, color=RGBColor(0xAA,0xCC,0xFF), align=PP_ALIGN.CENTER)
    # Page badge
    b = rrect(slide, Inches(11.95), Inches(0.18), Inches(1.2), Inches(0.42), fill=badge_color)
    txb(slide, Inches(11.95), Inches(0.2), Inches(1.2), Inches(0.38),
        f"PAGE {page_n} / {page_total}", size=9, bold=True,
        color=DARK_TEXT if badge_color==GOLD else WHITE, align=PP_ALIGN.CENTER)

def footer(slide, left_text, right_text="Confidential | Official Use Only"):
    rect(slide, 0, H-Inches(0.26), W, Inches(0.26), fill=RGBColor(0x03,0x09,0x1C))
    txb(slide, Inches(0.2), H-Inches(0.26), Inches(7), Inches(0.26),
        left_text, size=7, color=MID_GRAY)
    txb(slide, Inches(9.5), H-Inches(0.26), Inches(3.7), Inches(0.26),
        right_text, size=7, color=MID_GRAY, align=PP_ALIGN.RIGHT)

def feature_card(slide, x, y, w, h, num, icon, title, bullets, accent_rgb):
    r2, g2, b2 = accent_rgb
    ac = RGBColor(r2, g2, b2)
    card = rrect(slide, x, y, w, h, fill=RGBColor(0x0E,0x25,0x50))
    rect(slide, x, y, w, Inches(0.065), fill=ac)
    # Number badge
    nb = rect(slide, x+Inches(0.08), y+Inches(0.1), Inches(0.38), Inches(0.38), fill=ac)
    txb(slide, x+Inches(0.08), y+Inches(0.1), Inches(0.38), Inches(0.38),
        num, size=11, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    # Icon
    txb(slide, x+Inches(0.52), y+Inches(0.08), Inches(0.42), Inches(0.4),
        icon, size=17, color=WHITE)
    # Title
    txb(slide, x+Inches(0.08), y+Inches(0.52), w-Inches(0.16), Inches(0.48),
        title, size=9.5, bold=True, color=WHITE, wrap=True)
    # Divider
    rect(slide, x+Inches(0.08), y+Inches(1.05), w-Inches(0.16), Inches(0.012), fill=ac)
    # Bullets
    for i, b in enumerate(bullets):
        txb(slide, x+Inches(0.14), y+Inches(1.12)+int(i*Inches(0.38)),
            w-Inches(0.22), Inches(0.38),
            f"  {b}", size=7.8, color=RGBColor(0xCC,0xDD,0xFF), wrap=True)

# ══════════════════════════════════════════════════════════════════════════════
# Synthetic Desktop App screenshots (since offscreen rendering garbles fonts)
# ══════════════════════════════════════════════════════════════════════════════

def make_desktop_login(W_px=800, H_px=600):
    """Render a faithful replica of the PyQt6 login dialog"""
    img = Image.new('RGB', (W_px, H_px), (22, 32, 56))
    draw = ImageDraw.Draw(img)
    # Window background
    for y in range(H_px):
        r = int(22 + 10*(y/H_px)); g = int(32 + 15*(y/H_px)); b = int(56 + 20*(y/H_px))
        draw.line([(0,y),(W_px,y)], fill=(r,g,b))
    # Card
    cw, ch = 440, 500
    cx, cy = (W_px-cw)//2, (H_px-ch)//2
    # Card shadow
    for s in range(8, 0, -1):
        draw.rounded_rectangle([cx-s, cy-s, cx+cw+s, cy+ch+s], radius=16,
                                fill=(10, 15, 35), outline=None)
    draw.rounded_rectangle([cx, cy, cx+cw, cy+ch], radius=14, fill=(255,255,255))
    # App icon area
    icon_cx = cx + cw//2
    draw.rounded_rectangle([icon_cx-32, cy+28, icon_cx+32, cy+92], radius=12,
                           fill=(14, 90, 230))
    draw.text((icon_cx-10, cy+42), "OSM", fill=(255,255,255))
    # Title
    draw.text((icon_cx-80, cy+102), "OSM Scanner Studio", fill=(10,20,50))
    draw.text((icon_cx-70, cy+128), "Sign in to continue", fill=(100,110,140))

    # Username field
    fy = cy + 165
    draw.text((cx+30, fy), "Username", fill=(40,60,100))
    draw.rounded_rectangle([cx+30, fy+20, cx+cw-30, fy+56], radius=8,
                            fill=(245,247,252), outline=(180,190,220))
    draw.text((cx+50, fy+32), "admin", fill=(30,45,80))

    # Password field
    fy2 = fy + 80
    draw.text((cx+30, fy2), "Password", fill=(40,60,100))
    draw.rounded_rectangle([cx+30, fy2+20, cx+cw-30, fy2+56], radius=8,
                            fill=(245,247,252), outline=(180,190,220))
    draw.text((cx+50, fy2+32), "••••••••••", fill=(30,45,80))

    # Remember me checkbox
    ry = fy2 + 70
    draw.rounded_rectangle([cx+30, ry, cx+50, ry+20], radius=4, fill=(14,90,230))
    draw.text((cx+25, ry+1), "  Remember me", fill=(60,80,120))

    # Sign In button
    by = ry + 36
    draw.rounded_rectangle([cx+30, by, cx+cw-30, by+46], radius=10, fill=(14,90,230))
    draw.text((cx+cw//2-28, by+12), "Sign In", fill=(255,255,255))

    # Window title bar (simulated)
    draw.rectangle([0,0,W_px,32], fill=(14,22,48))
    draw.ellipse([10,10,22,22], fill=(220,60,60))
    draw.ellipse([30,10,42,22], fill=(220,180,0))
    draw.ellipse([50,10,62,22], fill=(60,180,60))
    draw.text((W_px//2-80, 8), "Sign In - OSM Scanner Studio", fill=(180,200,240))

    return img.filter(ImageFilter.GaussianBlur(0.3))


def make_desktop_main(W_px=1200, H_px=800):
    """Render OSM Scanner Studio main window"""
    img = Image.new('RGB', (W_px, H_px), (240, 243, 250))
    draw = ImageDraw.Draw(img)

    # Title bar
    draw.rectangle([0,0,W_px,34], fill=(14,22,48))
    draw.ellipse([10,11,22,23], fill=(220,60,60))
    draw.ellipse([30,11,42,23], fill=(220,180,0))
    draw.ellipse([50,11,62,23], fill=(60,180,60))
    draw.text((W_px//2-90, 9), "OSM Scanner Studio  -  Batch B-2024-11", fill=(180,200,240))

    # Sidebar
    SBW = 200
    draw.rectangle([0,34,SBW,H_px], fill=(16,24,50))
    draw.rectangle([0,34,SBW,70], fill=(10,16,38))
    draw.text((16, 46), "OSM Scanner Suite", fill=(160,200,255))
    menu = [
        ("SCANNER", 85, True, (0,80,200)),
        ("Scan Config", 110, False, None),
        ("Page Validation", 132, False, None),
        ("PDF Generator", 154, False, None),
        ("HOT FOLDER", 185, True, None),
        ("Watcher Setup", 210, False, None),
        ("Batch Monitor", 232, False, None),
        ("HISTORY", 263, True, None),
        ("Scan Records", 288, False, None),
        ("PDF Archive", 310, False, None),
        ("SETTINGS", 341, True, None),
        ("Preferences", 366, False, None),
        ("Sync Manager", 388, False, None),
    ]
    for label, my, is_header, hi_color in menu:
        if is_header:
            draw.text((16, my), label, fill=(80,120,200))
        elif hi_color:
            draw.rectangle([0, my-4, SBW, my+22], fill=hi_color)
            draw.text((26, my), label, fill=(255,255,255))
        else:
            draw.text((26, my), label, fill=(140,170,220))

    # Main content area
    MX = SBW + 1
    # Toolbar
    draw.rectangle([MX, 34, W_px, 68], fill=(255,255,255))
    draw.line([(MX,68),(W_px,68)], fill=(210,215,230), width=1)
    # Toolbar buttons
    btns = [("New Batch", MX+10), ("Load Folder", MX+90), ("Start Scan", MX+180),
            ("Validate", MX+270), ("Gen PDF", MX+350), ("Upload", MX+430)]
    for label, bx in btns:
        col = (14,90,230) if label=="Start Scan" else (40,60,100)
        bg = (14,90,230) if label=="Start Scan" else (240,243,250)
        draw.rounded_rectangle([bx, 42, bx+74, 62], radius=5, fill=bg, outline=(180,190,220))
        draw.text((bx+6, 48), label, fill=(255,255,255) if label=="Start Scan" else (40,60,100))

    # Content: Scan configuration panel
    PY = 80
    # Left panel: scan config
    PW = 350
    draw.rounded_rectangle([MX+10, PY, MX+PW, PY+340], radius=8,
                            fill=(255,255,255), outline=(210,215,230))
    draw.text((MX+20, PY+12), "SCAN CONFIGURATION", fill=(40,60,120))
    draw.line([(MX+10, PY+30),(MX+PW, PY+30)], fill=(210,215,230))
    fields = [
        ("Project Name:", "B.Tech CSE Sem-7 2024", PY+40),
        ("Subject Code:", "CS701", PY+78),
        ("Barcode Prefix:", "2024CSE", PY+116),
        ("Input Folder:", "D:\\Scans\\Batch-11\\", PY+154),
        ("Output Folder:", "D:\\PDFs\\Batch-11\\", PY+192),
        ("DPI Setting:", "300 dpi", PY+230),
        ("Page Validation:", "[x] Enabled", PY+268),
    ]
    for lbl, val, fy in fields:
        draw.text((MX+20, fy), lbl, fill=(80,100,140))
        draw.rounded_rectangle([MX+140, fy-4, MX+PW-10, fy+20], radius=4,
                                fill=(245,248,255), outline=(190,200,220))
        draw.text((MX+148, fy), val, fill=(14,30,80))

    # Right panel: scan status table
    SW = W_px - MX - PW - 30
    SX = MX + PW + 20
    draw.rounded_rectangle([SX, PY, SX+SW, PY+340], radius=8,
                            fill=(255,255,255), outline=(210,215,230))
    draw.text((SX+12, PY+12), "SCAN STATUS  —  Batch B-2024-11", fill=(40,60,120))
    draw.line([(SX, PY+30),(SX+SW, PY+30)], fill=(210,215,230))
    # Progress bar
    pct = 0.68
    draw.rectangle([SX+12, PY+36, SX+SW-12, PY+52], fill=(230,235,245), outline=(200,210,230))
    draw.rectangle([SX+12, PY+36, SX+12+int((SW-24)*pct), PY+52], fill=(14,90,230))
    draw.text((SX+12, PY+56), f"68% Complete  |  847 / 1,247 pages scanned", fill=(60,80,140))

    # Table header
    draw.rectangle([SX+10, PY+76, SX+SW-10, PY+96], fill=(14,40,100))
    draw.text((SX+14, PY+80), "Booklet ID       Pages   Missing   Dups   Status", fill=(200,220,255))
    rows = [
        ("B-2024-11-001","24","—","—","OK",    (0,160,80)),
        ("B-2024-11-002","24","—","—","OK",    (0,160,80)),
        ("B-2024-11-003","22","2","—","WARN",  (200,140,0)),
        ("B-2024-11-004","24","—","—","OK",    (0,160,80)),
        ("B-2024-11-005","24","—","1","WARN",  (200,140,0)),
        ("B-2024-11-006","24","—","—","OK",    (0,160,80)),
        ("B-2024-11-007","23","1","—","WARN",  (200,140,0)),
        ("B-2024-11-008","24","—","—","OK",    (0,160,80)),
        ("B-2024-11-009","24","—","—","OK",    (0,160,80)),
        ("B-2024-11-010","24","—","—","OK",    (0,160,80)),
    ]
    for ri, (bid, pg, ms, dp, st, sc) in enumerate(rows):
        ry = PY+98+ri*22
        bg = (248,250,255) if ri%2==0 else (240,244,252)
        draw.rectangle([SX+10, ry, SX+SW-10, ry+21], fill=bg)
        draw.text((SX+14,  ry+4), bid, fill=(14,30,80))
        draw.text((SX+140, ry+4), pg,  fill=(40,60,100))
        draw.text((SX+180, ry+4), ms,  fill=(180,60,60) if ms!="—" else (120,140,180))
        draw.text((SX+220, ry+4), dp,  fill=(180,60,60) if dp!="—" else (120,140,180))
        draw.text((SX+260, ry+4), st,  fill=sc)

    # Bottom status bar
    draw.rectangle([0, H_px-26, W_px, H_px], fill=(14,22,48))
    draw.text((16, H_px-18), "Scanner: Fujitsu fi-7900  |  Connected  |  Speed: 120 ppm  |  "
              "Batch B-2024-11  |  Pages: 847  |  Errors: 2  |  Status: SCANNING", fill=(140,170,220))

    return img.filter(ImageFilter.GaussianBlur(0.3))


def make_desktop_scanner_config(W_px=1200, H_px=800):
    """Render OSM Scanner visual template editor"""
    img = Image.new('RGB', (W_px, H_px), (240, 243, 250))
    draw = ImageDraw.Draw(img)
    # Title bar
    draw.rectangle([0,0,W_px,34], fill=(14,22,48))
    draw.ellipse([10,11,22,23], fill=(220,60,60))
    draw.ellipse([30,11,42,23], fill=(220,180,0))
    draw.ellipse([50,11,62,23], fill=(60,180,60))
    draw.text((W_px//2-110, 9), "Visual Template Editor — Page Layout Configuration", fill=(180,200,240))
    # Sidebar same
    SBW = 200
    draw.rectangle([0,34,SBW,H_px], fill=(16,24,50))
    draw.text((16, 50), "OSM Scanner Suite", fill=(160,200,255))
    # Template panel
    MX = SBW+10
    PY = 44
    # Left: controls
    draw.rounded_rectangle([MX, PY, MX+280, H_px-40], radius=8,
                            fill=(255,255,255), outline=(210,215,230))
    draw.text((MX+12, PY+12), "TEMPLATE SETTINGS", fill=(40,60,120))
    draw.line([(MX, PY+30),(MX+280, PY+30)], fill=(210,215,230))
    settings = [
        ("Page Format:",  "A4 Portrait (210×297mm)", PY+42),
        ("Orientation:",  "Portrait", PY+78),
        ("Top Margin:",   "15 mm", PY+114),
        ("Bottom Margin:","15 mm", PY+150),
        ("Left Margin:",  "15 mm", PY+186),
        ("Right Margin:", "15 mm", PY+222),
        ("Barcode Zone:", "Top-Right  12×35 mm", PY+258),
        ("Page# Zone:",   "Bottom-Centre  10×25 mm", PY+294),
        ("Skip Pages:",   "Cover, Last", PY+330),
        ("OCR Engine:",   "Tesseract v5.3", PY+366),
        ("Blur Mask:",    "Enabled (Face Detection)", PY+402),
    ]
    for lbl, val, fy in settings:
        draw.text((MX+16, fy), lbl, fill=(80,100,140))
        draw.text((MX+130, fy), val, fill=(14,30,80))

    # Right: page preview
    PX = MX+300
    PW2 = 240
    PH2 = 340
    # A4 page representation
    draw.rounded_rectangle([PX, PY+20, PX+PW2, PY+PH2], radius=4,
                            fill=(255,255,255), outline=(180,190,210))
    draw.text((PX+10, PY+28), "ANSWER BOOKLET PREVIEW", fill=(80,100,140))
    # Barcode zone (top right)
    draw.rectangle([PX+PW2-55, PY+30, PX+PW2-10, PY+66], fill=(220,235,255), outline=(100,140,220))
    draw.text((PX+PW2-52, PY+40), "BARCODE", fill=(60,100,200))
    draw.text((PX+PW2-52, PY+54), "ZONE", fill=(60,100,200))
    # Page number zone (bottom center)
    draw.rectangle([PX+PW2//2-30, PY+PH2-45, PX+PW2//2+30, PY+PH2-20], fill=(255,235,200), outline=(200,140,0))
    draw.text((PX+PW2//2-18, PY+PH2-38), "PG NO.", fill=(150,100,0))
    # Content lines
    for li in range(16):
        ly = PY+80+li*14
        draw.line([(PX+15, ly),(PX+PW2-15, ly)], fill=(210,215,225), width=1)
    # Margin guides (dashed)
    for i in range(0, PW2, 8):
        draw.point((PX+15, PY+70+i//2), fill=(180,180,220))
    # Zone labels
    draw.text((PX+PW2+10, PY+45), "Barcode ROI:", fill=(60,80,140))
    draw.text((PX+PW2+10, PY+58), "Top-Right 12x35mm", fill=(40,60,120))
    draw.text((PX+PW2+10, PY+90), "Page# Region:", fill=(60,80,140))
    draw.text((PX+PW2+10, PY+103), "Bottom-Center", fill=(40,60,120))
    draw.text((PX+PW2+10, PY+135), "Blur Mask:", fill=(60,80,140))
    draw.text((PX+PW2+10, PY+148), "Active (Face zone)", fill=(40,60,120))

    # Action buttons
    for bi, (label, bcolor) in enumerate([("Save Template",(14,90,230)),("Test Scan",(0,140,80)),("Reset",(160,60,60))]):
        bx = MX + bi*96 + 4
        draw.rounded_rectangle([bx, H_px-36, bx+88, H_px-12], radius=5, fill=bcolor)
        draw.text((bx+8, H_px-28), label, fill=(255,255,255))

    # Status bar
    draw.rectangle([0, H_px-10, W_px, H_px], fill=(14,22,48))
    draw.text((16, H_px-8), "Template saved  |  Test: PASSED  |  Barcode detection: OK", fill=(140,170,220))
    return img.filter(ImageFilter.GaussianBlur(0.3))


def make_desktop_pdf_records(W_px=1200, H_px=800):
    """Render PDF Audit Records screen"""
    img = Image.new('RGB', (W_px, H_px), (240, 243, 250))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0,0,W_px,34], fill=(14,22,48))
    draw.ellipse([10,11,22,23], fill=(220,60,60)); draw.ellipse([30,11,42,23], fill=(220,180,0)); draw.ellipse([50,11,62,23], fill=(60,180,60))
    draw.text((W_px//2-80, 9), "PDF Audit Records & Traceability", fill=(180,200,240))
    SBW=200
    draw.rectangle([0,34,SBW,H_px], fill=(16,24,50))
    draw.text((16,50),"OSM Scanner Suite",fill=(160,200,255))

    MX=SBW+10
    # Summary cards
    for ci, (label, val, col) in enumerate([
        ("Total Batches","24",(14,90,230)),
        ("PDFs Generated","15,420",(0,150,80)),
        ("Booklets Uploaded","14,850",(0,120,180)),
        ("Errors Found","52",(190,60,60)),
    ]):
        cx2 = MX + ci*240
        draw.rounded_rectangle([cx2, 44, cx2+230, 110], radius=8, fill=(255,255,255), outline=(210,215,230))
        draw.rectangle([cx2, 44, cx2+230, 48], fill=col)
        draw.text((cx2+14, 54), label, fill=(80,100,140))
        draw.text((cx2+14, 76), val, fill=(10,20,60))

    # Records table
    TY = 120
    draw.rounded_rectangle([MX, TY, W_px-10, H_px-36], radius=8, fill=(255,255,255), outline=(210,215,230))
    draw.text((MX+14, TY+12), "PDF GENERATION RECORDS", fill=(40,60,120))
    draw.line([(MX, TY+30),(W_px-10, TY+30)], fill=(210,215,230))
    draw.rectangle([MX+8, TY+32, W_px-18, TY+52], fill=(14,40,100))
    draw.text((MX+14, TY+36), "Batch ID         Date             Booklets   PDFs   Errors   Upload Status   Operator", fill=(200,220,255))
    records = [
        ("B-2024-11","2024-11-15 09:32","124","124","0","Uploaded","Op. Sharma"),
        ("B-2024-10","2024-11-14 11:17","118","118","0","Uploaded","Op. Sharma"),
        ("B-2024-09","2024-11-13 14:05","130","129","1","Uploaded","Op. Kumar"),
        ("B-2024-08","2024-11-12 10:30","115","115","0","Uploaded","Op. Verma"),
        ("B-2024-07","2024-11-11 09:00","122","121","1","Uploaded","Op. Sharma"),
        ("B-2024-06","2024-11-10 15:45","110","110","0","Uploaded","Op. Kumar"),
        ("B-2024-05","2024-11-09 10:12","128","128","0","Uploaded","Op. Verma"),
        ("B-2024-04","2024-11-08 11:30","119","118","1","Uploaded","Op. Sharma"),
        ("B-2024-03","2024-11-07 09:50","112","112","0","Uploaded","Op. Kumar"),
        ("B-2024-02","2024-11-06 14:20","125","125","0","Uploaded","Op. Verma"),
        ("B-2024-01","2024-11-05 10:05","108","108","0","Uploaded","Op. Sharma"),
    ]
    for ri, row in enumerate(records):
        ry = TY+54+ri*24
        bg = (248,250,255) if ri%2==0 else (240,244,252)
        draw.rectangle([MX+8, ry, W_px-18, ry+23], fill=bg)
        bid, dt, bk, pdf, err, upl, op = row
        ec = (180,60,60) if err!="0" else (0,140,80)
        draw.text((MX+14,  ry+5), bid, fill=(14,30,80))
        draw.text((MX+130, ry+5), dt,  fill=(40,60,100))
        draw.text((MX+300, ry+5), bk,  fill=(40,60,100))
        draw.text((MX+360, ry+5), pdf, fill=(40,60,100))
        draw.text((MX+410, ry+5), err, fill=ec)
        draw.text((MX+460, ry+5), upl, fill=(0,140,80))
        draw.text((MX+580, ry+5), op,  fill=(80,100,140))
    draw.rectangle([0,H_px-26,W_px,H_px], fill=(14,22,48))
    draw.text((16,H_px-18),"Records: 24 batches | 15,420 PDFs generated | Last sync: 2024-11-15 09:35:12", fill=(140,170,220))
    return img.filter(ImageFilter.GaussianBlur(0.3))


# ══════════════════════════════════════════════════════════════════════════════
# Slide builders
# ══════════════════════════════════════════════════════════════════════════════

def slide1_desktop_scanning(slide):
    """Page 1: Desktop App — Scanning & Validation"""
    header(slide,
           "Smart OSM Scanning Software – Desktop Application",
           "High-Speed Answer Booklet Digitization with Intelligent Page Validation",
           1, 4, accent_color=BLUE, badge_color=GOLD)
    footer(slide, "OSM Scanner Studio — Desktop Application  |  v2.4")
    divider(slide, int(Inches(1.35)))

    # Hero: desktop main window screenshot
    desktop_img = make_desktop_main(1440, 960)
    hero_w = Inches(7.6)
    hero_h = Inches(2.75)
    hero_x = Inches(0.15)
    hero_y = Inches(1.42)
    add_pic(slide, desktop_img, hero_x, hero_y, hero_w, hero_h)
    # Hero label
    rect(slide, hero_x, hero_y+hero_h, hero_w, Inches(0.2), fill=BLUE)
    txb(slide, hero_x, hero_y+hero_h, hero_w, Inches(0.2),
        "OSM Scanner Studio — Live Scan Monitor  |  Batch Processing Dashboard  |  Real-time Status",
        size=7, color=WHITE, align=PP_ALIGN.CENTER)

    # Login screenshot (smaller, side)
    login_img = make_desktop_login(600, 450)
    login_w = Inches(2.8)
    login_h = Inches(2.1)
    login_x = hero_x + hero_w + Inches(0.12)
    login_y = hero_y + Inches(0.0)
    add_pic(slide, login_img, login_x, login_y, login_w, login_h)
    rect(slide, login_x, login_y+login_h, login_w, Inches(0.2), fill=STEEL)
    txb(slide, login_x, login_y+login_h, login_w, Inches(0.2),
        "Login Screen — Role-based Authentication",
        size=7, color=WHITE, align=PP_ALIGN.CENTER)

    # PDF Records screenshot (small, below login)
    pdf_img = make_desktop_pdf_records(1000, 500)
    pr_w = Inches(2.8)
    pr_h = Inches(0.52)
    pr_x = login_x
    pr_y = login_y + login_h + Inches(0.24)
    add_pic(slide, pdf_img, pr_x, pr_y, pr_w, pr_h)
    rect(slide, pr_x, pr_y+pr_h, pr_w, Inches(0.14), fill=STEEL)
    txb(slide, pr_x, pr_y+pr_h, pr_w, Inches(0.14),
        "PDF Audit Records", size=6.5, color=WHITE, align=PP_ALIGN.CENTER)

    divider(slide, int(hero_y + hero_h + Inches(0.42)))

    # Feature cards
    features = [
        ("01","🖨","High-Speed Document Scanning",
         ["Direct integration with CZUR & Fujitsu scanner machines",
          "Supports bulk answer booklet scanning operations",
          "Efficient handling of large examination volumes",
          "Smooth, continuous & uninterrupted scanning flow"],
         (0,80,180)),
        ("02","✅","Intelligent Page Validation",
         ["Auto-detects and validates printed page numbers via OCR",
          "Identifies missing pages and duplicate page sheets",
          "Detects incorrect page sequences in real time",
          "Ensures completeness of every answer booklet"],
         (0,120,60)),
        ("03","📋","Automated PDF Generation",
         ["Converts scanned images into individual PDF booklets",
          "Generates candidate-wise PDF documents automatically",
          "Maintains page sequence and document integrity",
          "Organizes PDF files for web upload and processing"],
         (140,80,0)),
        ("04","⚙","Scanning Quality & Error Management",
         ["Identifies scanning errors and invalid/blank pages",
          "Supports rescanning of incorrect or missing pages",
          "Provides live scanning progress and validation status",
          "Maintains complete, auditable scanning records"],
         (140,0,80)),
    ]
    card_top = int(hero_y + hero_h + Inches(0.65))
    card_h   = Inches(2.65)
    card_w   = Inches(3.1)
    gap      = Inches(0.1)
    total_w  = 4*card_w + 3*gap
    start_x  = int((W - total_w) / 2)

    for fi, f in enumerate(features):
        cx = start_x + fi*(card_w+gap)
        feature_card(slide, cx, card_top, card_w, card_h,
                     f[0], f[1], f[2], f[3], f[4])


def slide2_desktop_pdf_upload(slide):
    """Page 2: Desktop App — PDF Upload, Sync & Configuration"""
    header(slide,
           "Desktop Application — PDF Upload & Sync Manager",
           "Automated PDF Transfer, Database Sync & Configuration Management",
           2, 4, accent_color=STEEL, badge_color=BLUE)
    footer(slide, "OSM Scanner Studio — Desktop Application  |  v2.4")
    divider(slide, int(Inches(1.35)))

    # Hero: template editor
    tpl_img = make_desktop_scanner_config(1440, 960)
    hero_w = Inches(7.6)
    hero_h = Inches(2.75)
    hero_x = Inches(0.15)
    hero_y = Inches(1.42)
    add_pic(slide, tpl_img, hero_x, hero_y, hero_w, hero_h)
    rect(slide, hero_x, hero_y+hero_h, hero_w, Inches(0.2), fill=STEEL)
    txb(slide, hero_x, hero_y+hero_h, hero_w, Inches(0.2),
        "Visual Template Editor — Barcode Zone, Page# Region, OCR Masking Configuration",
        size=7, color=WHITE, align=PP_ALIGN.CENTER)

    # PDF Records beside hero
    pdf_img = make_desktop_pdf_records(900, 700)
    pr_w = Inches(5.3)
    pr_h = Inches(2.75)
    pr_x = hero_x + hero_w + Inches(0.12)
    pr_y = hero_y
    add_pic(slide, pdf_img, pr_x, pr_y, pr_w, pr_h)
    rect(slide, pr_x, pr_y+pr_h, pr_w, Inches(0.2), fill=BLUE)
    txb(slide, pr_x, pr_y+pr_h, pr_w, Inches(0.2),
        "PDF Generation Records  |  Upload Audit Trail  |  Batch Traceability",
        size=7, color=WHITE, align=PP_ALIGN.CENTER)

    divider(slide, int(hero_y + hero_h + Inches(0.42)))

    # Feature cards
    features = [
        ("05","☁","Automated PDF Upload & Sync",
         ["Auto-transfers generated PDFs to web application",
          "Maintains candidate-wise document organization",
          "Background sync with retry on connection failure",
          "Upload progress monitoring with status logs"],
         (0,100,180)),
        ("06","🔧","Visual Template Configuration",
         ["Interactive visual editor for page layout templates",
          "Define barcode zone, page number OCR regions",
          "Blur mask setup for face/identity protection",
          "Skip-page rules and page range configuration"],
         (80,0,160)),
        ("07","📊","Database Sync & Record Management",
         ["Syncs scan records with central web database",
          "Maintains complete booklet and batch audit logs",
          "Tracks PDF generation and upload history",
          "Provides operator-wise scanning accountability"],
         (0,110,80)),
        ("08","🔒","Role-based Access & Security",
         ["Login with role-based permission control",
          "Operator, supervisor, and admin access levels",
          "Secure credential storage with auto-lock timeout",
          "Complete activity logging for audit compliance"],
         (160,80,0)),
    ]
    card_top = int(hero_y + hero_h + Inches(0.65))
    card_h   = Inches(2.65)
    card_w   = Inches(3.1)
    gap      = Inches(0.1)
    total_w  = 4*card_w + 3*gap
    start_x  = int((W - total_w)/2)

    for fi, f in enumerate(features):
        cx = start_x + fi*(card_w+gap)
        feature_card(slide, cx, card_top, card_w, card_h,
                     f[0], f[1], f[2], f[3], f[4])


def add_web_screenshot(slide, shot_name, x, y, w, h, label):
    """Add a web app screenshot from the final shots dir with a label"""
    path = SHOT_DIR / f"{shot_name}.png"
    if path.exists() and path.stat().st_size > 50000:
        # Crop top portion (the UI-rich area)
        img = Image.open(path)
        iw, ih = img.size
        crop_h = int(ih * 0.75)
        cropped = img.crop((0, 0, iw, crop_h))
        add_pic(slide, cropped, x, y, w, h)
    else:
        # Fallback placeholder
        rect(slide, x, y, w, h, fill=RGBColor(0x0E,0x25,0x50))
        txb(slide, x, y, w, h, f"[{shot_name}]", size=10, color=WHITE,
            align=PP_ALIGN.CENTER)
    # Label bar
    rect(slide, x, y+h, w, Inches(0.2), fill=TEAL)
    txb(slide, x, y+h, w, Inches(0.2), label, size=7, color=WHITE, align=PP_ALIGN.CENTER)


def slide3_web_login_dashboard(slide):
    """Page 3: Web App — Login + Admin Dashboard"""
    header(slide,
           "OSM Web Portal — Administrator Dashboard",
           "Centralized Web-Based Examination Management & Monitoring System",
           3, 4, accent_color=TEAL, badge_color=GOLD)
    footer(slide, "OSM Web Portal (React.js + ASP.NET Core API)  |  v3.1")
    divider(slide, int(Inches(1.35)), color=TEAL)

    # Workflow banner
    wf_y = Inches(1.42)
    wf_h = Inches(0.56)
    rect(slide, Inches(0.12), wf_y, W-Inches(0.24), wf_h, fill=RGBColor(0x06,0x14,0x2C))
    steps = [
        ("Scan\nDesktop","🖨"),(  "PDF\nGenerate","📋"),("Web\nUpload","☁"),
        ("Admin\nDashboard","📊"),("Assign\nExaminers","👩‍🏫"),("Digital\nMarking","✍"),("Reports","📈")
    ]
    sw = int((W - Inches(0.4)) / len(steps))
    for si, (label, icon) in enumerate(steps):
        sx = int(Inches(0.12)) + si*sw
        col = (0, 100+si*10, 180-si*5)
        rect(slide, sx+2, wf_y+Inches(0.04), sw-4, wf_h-Inches(0.08),
             fill=RGBColor(*col))
        txb(slide, sx+2, wf_y+Inches(0.06), sw-4, wf_h-Inches(0.1),
            f"{icon} {label}", size=7.5, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
        if si < len(steps)-1:
            txb(slide, sx+sw-10, wf_y+Inches(0.14), Inches(0.3), Inches(0.3),
                "▶", size=10, color=CYAN, align=PP_ALIGN.CENTER)

    hero_y = wf_y + wf_h + Inches(0.08)

    # Login screenshot
    login_path = ORIG_DIR / "web_01_login.png"
    login_w = Inches(3.2)
    login_h = Inches(2.3)
    if login_path.exists():
        img = Image.open(login_path)
        iw, ih = img.size
        # crop center card
        crop = img.crop((int(iw*0.25), int(ih*0.05), int(iw*0.75), int(ih*0.95)))
        add_pic(slide, crop, Inches(0.15), hero_y, login_w, login_h)
    rect(slide, Inches(0.15), hero_y+login_h, login_w, Inches(0.2), fill=TEAL)
    txb(slide, Inches(0.15), hero_y+login_h, login_w, Inches(0.2),
        "OSM Portal Login  |  Secure Role-based Authentication",
        size=7, color=WHITE, align=PP_ALIGN.CENTER)

    # Admin dashboard screenshot
    dash_x = Inches(0.15) + login_w + Inches(0.12)
    dash_w = W - dash_x - Inches(0.15)
    add_web_screenshot(slide, "02_admin_dashboard", dash_x, hero_y, dash_w, login_h,
                       "OSM Admin Console — Global Statistics, University Management, System Status")

    divider(slide, int(hero_y + login_h + Inches(0.42)), color=TEAL)

    # Feature cards
    features = [
        ("09","🏠","Secure Web Portal Login",
         ["Role-based access: Admin, Coordinator, Examiner",
          "Secure session management with HttpOnly cookies",
          "Forgot password & user invitation workflow",
          "Demo credentials for evaluator onboarding"],
         (0,120,110)),
        ("10","📊","Administrator Dashboard",
         ["Global exam statistics across all universities",
          "University, college, and project overview",
          "System status and board admin control panel",
          "Performance metrics and completion tracking"],
         (0,100,180)),
        ("11","🏛","University & College Management",
         ["Add and manage affiliated universities/colleges",
          "Configure departments, courses, and subjects",
          "Role assignment and permission management",
          "Institution-wise project and paper tracking"],
         (60,0,160)),
        ("12","⚙","System Configuration",
         ["Question type and section master management",
          "Role and permission configuration for all users",
          "Subject-paper request and approval workflow",
          "Global system settings and security controls"],
         (0,120,60)),
    ]
    card_top = int(hero_y + login_h + Inches(0.65))
    card_h   = Inches(2.4)
    card_w   = Inches(3.1)
    gap      = Inches(0.1)
    total_w  = 4*card_w + 3*gap
    start_x  = int((W - total_w)/2)

    for fi, f in enumerate(features):
        cx = start_x + fi*(card_w+gap)
        feature_card(slide, cx, card_top, card_w, card_h,
                     f[0], f[1], f[2], f[3], f[4])


def slide4_web_assignment_marking(slide):
    """Page 4: Web App — Script Assignment, Examiners & Marking"""
    header(slide,
           "OSM Web Portal — Script Assignment & Digital Evaluation",
           "Examiner Assignment, Digital Answer Booklet Marking & Reporting System",
           4, 4, accent_color=TEAL, badge_color=TEAL_LT)
    footer(slide, "OSM Web Portal (React.js + ASP.NET Core API)  |  v3.1")
    divider(slide, int(Inches(1.35)), color=TEAL)

    hero_y = Inches(1.42)

    # Users management screenshot
    users_x = Inches(0.15)
    users_w = Inches(6.4)
    users_h = Inches(2.5)
    add_web_screenshot(slide, "06_users", users_x, hero_y, users_w, users_h,
                       "Personnel & Users Management — Examiners, Coordinators, Role Assignment")

    # Projects screenshot
    proj_x = users_x + users_w + Inches(0.12)
    proj_w = W - proj_x - Inches(0.15)
    proj_h = Inches(2.5)
    add_web_screenshot(slide, "05_projects", proj_x, hero_y, proj_w, proj_h,
                       "Project Management — Exam Projects, Papers, Script Tracking")

    divider(slide, int(hero_y + users_h + Inches(0.42)), color=TEAL)

    # Feature cards
    features = [
        ("13","📁","Script Allocation to Examiners",
         ["Assign digital answer booklets to designated examiners",
          "Even distribution, daily quota, or custom ratio modes",
          "Monitor assigned, evaluated, and pending booklets",
          "Re-allocation and de-allocation support"],
         (0,120,110)),
        ("14","✍","Digital Answer Booklet Marking",
         ["View scanned answer booklet PDFs in browser",
          "Award marks per section with structured interface",
          "Annotation and comment tools for evaluators",
          "Automatic mark totalling and submission"],
         (0,100,180)),
        ("15","📈","Reports & Analytics",
         ["Subject-wise, section-wise evaluation reports",
          "Examiner performance and completion tracking",
          "Export reports to Excel, PDF formats",
          "Transparent, audit-ready evaluation records"],
         (120,80,0)),
        ("16","🎓","Student Portal & Result Access",
         ["Student self-registration and profile management",
          "Secure access to evaluation results and feedback",
          "Subject paper request and subject-examiner matching",
          "Transparent, end-to-end evaluation traceability"],
         (60,0,140)),
    ]
    card_top = int(hero_y + users_h + Inches(0.65))
    card_h   = Inches(2.4)
    card_w   = Inches(3.1)
    gap      = Inches(0.1)
    total_w  = 4*card_w + 3*gap
    start_x  = int((W - total_w)/2)

    for fi, f in enumerate(features):
        cx = start_x + fi*(card_w+gap)
        feature_card(slide, cx, card_top, card_w, card_h,
                     f[0], f[1], f[2], f[3], f[4])


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main():
    prs = Presentation()
    prs.slide_width  = W
    prs.slide_height = H
    blank = prs.slide_layouts[6]  # completely blank

    print("Building Slide 1: Desktop App — Scanning & Validation...")
    slide1_desktop_scanning(prs.slides.add_slide(blank))
    print("Done.")

    print("Building Slide 2: Desktop App — PDF Upload & Sync...")
    slide2_desktop_pdf_upload(prs.slides.add_slide(blank))
    print("Done.")

    print("Building Slide 3: Web Portal — Login & Admin Dashboard...")
    slide3_web_login_dashboard(prs.slides.add_slide(blank))
    print("Done.")

    print("Building Slide 4: Web Portal — Script Assignment & Marking...")
    slide4_web_assignment_marking(prs.slides.add_slide(blank))
    print("Done.")

    prs.save(str(OUT_PATH))
    print(f"\nSaved: {OUT_PATH}  ({OUT_PATH.stat().st_size:,} bytes)")

if __name__ == "__main__":
    main()
