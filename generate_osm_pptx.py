"""
OSM Scanning Software – Professional 2-Page Product Showcase PPTX Generator
Generates a premium enterprise-grade PowerPoint presentation (A4 Landscape)
"""

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.oxml.ns import qn
from pptx.oxml import parse_xml
import io
import math
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import lxml.etree as etree

# ─── Color Palette ───────────────────────────────────────────────────────────
NAVY        = RGBColor(0x0A, 0x1A, 0x3A)   # Deep navy
BLUE        = RGBColor(0x00, 0x4E, 0xAD)   # Royal blue
LIGHT_BLUE  = RGBColor(0x00, 0x8C, 0xDD)   # Accent blue
STEEL       = RGBColor(0x1A, 0x5C, 0x96)   # Steel blue
WHITE       = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT_GRAY  = RGBColor(0xF0, 0xF4, 0xF9)
MID_GRAY    = RGBColor(0xCB, 0xD5, 0xE1)
DARK_TEXT   = RGBColor(0x0D, 0x1B, 0x2A)
GOLD        = RGBColor(0xE8, 0xA0, 0x00)
TEAL        = RGBColor(0x00, 0x8B, 0x8B)
ACCENT_CYAN = RGBColor(0x00, 0xBF, 0xFF)
SUCCESS     = RGBColor(0x00, 0x96, 0x64)

LIGHT_BLUE  = RGBColor(0x00, 0x8C, 0xDD)

# ─── Slide Dimensions (A4 Landscape: 33.87 cm × 19.05 cm) ───────────────────
W = Inches(13.33)
H = Inches(7.5)


# ─── Helper: solid fill a shape ──────────────────────────────────────────────
def solid_fill(shape, color: RGBColor):
    shape.fill.solid()
    shape.fill.fore_color.rgb = color


def no_fill(shape):
    shape.fill.background()


def no_line(shape):
    shape.line.fill.background()


# ─── Helper: add text box ────────────────────────────────────────────────────
def add_textbox(slide, x, y, w, h, text, font_name="Calibri", font_size=12,
                bold=False, color=WHITE, align=PP_ALIGN.LEFT,
                italic=False, wrap=True, line_spacing=None):
    txb = slide.shapes.add_textbox(x, y, w, h)
    tf = txb.text_frame
    tf.word_wrap = wrap
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.name = font_name
    run.font.size = Pt(font_size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    if line_spacing:
        from pptx.util import Pt as Pt2
        p.line_spacing = Pt2(line_spacing)
    return txb


# ─── Helper: add rectangle ───────────────────────────────────────────────────
def add_rect(slide, x, y, w, h, fill_color=None, line_color=None,
             line_width=None, transparency=0):
    shape = slide.shapes.add_shape(
        1,  # MSO_SHAPE_TYPE.RECTANGLE
        x, y, w, h
    )
    if fill_color:
        solid_fill(shape, fill_color)
    else:
        no_fill(shape)
    if line_color:
        shape.line.color.rgb = line_color
        if line_width:
            shape.line.width = line_width
    else:
        no_line(shape)
    return shape


# ─── Helper: add rounded rectangle ───────────────────────────────────────────
def add_rounded_rect(slide, x, y, w, h, fill_color=None, line_color=None,
                     adj=0.1):
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    shape = slide.shapes.add_shape(
        5,  # ROUNDED_RECTANGLE
        x, y, w, h
    )
    # Set corner roundness
    sp = shape._element
    prstGeom = sp.find(qn('p:spPr')).find(qn('a:prstGeom'))
    if prstGeom is not None:
        avLst = prstGeom.find(qn('a:avLst'))
        if avLst is not None:
            for gd in avLst.findall(qn('a:gd')):
                if gd.get('name') == 'adj':
                    gd.set('fmla', f'val {int(adj*100000)}')

    if fill_color:
        solid_fill(shape, fill_color)
    else:
        no_fill(shape)
    if line_color:
        shape.line.color.rgb = line_color
    else:
        no_line(shape)
    return shape


# ─── Helper: PIL image → slide picture ───────────────────────────────────────
def pil_to_slide(slide, pil_img, x, y, w, h):
    buf = io.BytesIO()
    pil_img.save(buf, format='PNG')
    buf.seek(0)
    slide.shapes.add_picture(buf, x, y, w, h)


# ═══════════════════════════════════════════════════════════════════════════════
# IMAGE GENERATORS  (all synthetic – no external network calls)
# ═══════════════════════════════════════════════════════════════════════════════

def px(inches):
    """Convert inches to pixels at 96 dpi (screen)."""
    return int(inches * 96)


def make_scanner_hero(W_px=900, H_px=400):
    """
    Hero image: dark professional scanning environment
    Shows scanner silhouette + glowing screen + paper feed
    """
    img = Image.new('RGB', (W_px, H_px), (8, 20, 50))
    draw = ImageDraw.Draw(img)

    # Background gradient (manual bands)
    for y in range(H_px):
        ratio = y / H_px
        r = int(8 + 20 * ratio)
        g = int(20 + 30 * ratio)
        b = int(50 + 40 * ratio)
        draw.line([(0, y), (W_px, y)], fill=(r, g, b))

    # ── Scanner body (dark metallic box) ─────────────────────────────────────
    sx, sy, sw, sh = 50, 180, 420, 160
    draw.rectangle([sx, sy, sx+sw, sy+sh], fill=(30, 35, 50))
    draw.rectangle([sx+2, sy+2, sx+sw-2, sy+sh-2], fill=(40, 45, 65))
    # Glossy top highlight
    draw.rectangle([sx+5, sy+5, sx+sw-5, sy+20], fill=(55, 65, 90))

    # Paper feed slot
    slot_y = sy + 50
    draw.rectangle([sx+10, slot_y, sx+sw-10, slot_y+8], fill=(10, 10, 20))
    draw.rectangle([sx+10, slot_y+1, sx+sw-10, slot_y+4], fill=(0, 140, 220))

    # Paper sheet being scanned
    for i, offset in enumerate(range(-10, 80, 15)):
        alpha = max(30, 200 - i*30)
        paper_color = (230+i*3, 235+i*2, 240+i*2)
        draw.rectangle([sx+15+offset, slot_y-25, sx+30+offset, slot_y+2],
                       fill=paper_color)

    # Answer booklet stack
    for i in range(8):
        bx = 490 + i * 2
        by = 160 + i * 3
        bw, bh = 130, 170
        shade = max(180, 240 - i*8)
        draw.rectangle([bx, by, bx+bw, by+bh], fill=(shade, shade-5, shade-10))
        # Booklet lines
        for ly in range(by+20, by+bh-10, 12):
            draw.line([(bx+10, ly), (bx+bw-10, ly)], fill=(160, 160, 170), width=1)
        # Header bar on booklet
        draw.rectangle([bx, by, bx+bw, by+16], fill=(0, 70, 150))
    
    # Top booklet label
    draw.rectangle([492, 162, 622, 178], fill=(0, 70, 150))
    draw.text((496, 163), "ANSWER BOOKLET", fill=(255,255,255))

    # ── Monitor ───────────────────────────────────────────────────────────────
    mx, my, mw, mh = 630, 60, 250, 190
    # Stand
    draw.rectangle([mx+110, my+mh, mx+140, my+mh+20], fill=(35, 40, 55))
    draw.rectangle([mx+90, my+mh+18, mx+160, my+mh+26], fill=(30, 35, 50))
    # Bezel
    draw.rectangle([mx, my, mx+mw, my+mh], fill=(20, 22, 35))
    draw.rectangle([mx+4, my+4, mx+mw-4, my+mh-4], fill=(5, 8, 20))
    # Screen content – scanning app UI
    screen_x, screen_y = mx+6, my+6
    screen_w, screen_h = mw-12, mh-12
    # App background
    draw.rectangle([screen_x, screen_y, screen_x+screen_w, screen_y+screen_h],
                   fill=(12, 18, 40))
    # Title bar
    draw.rectangle([screen_x, screen_y, screen_x+screen_w, screen_y+22],
                   fill=(0, 50, 120))
    draw.text((screen_x+8, screen_y+5), "OSM Scanning Application v2.4",
              fill=(220, 230, 255))
    # Traffic lights
    for ci, cc in enumerate([(220,60,60),(220,180,0),(60,180,60)]):
        draw.ellipse([screen_x+screen_w-50+ci*16, screen_y+6,
                      screen_x+screen_w-40+ci*16, screen_y+16], fill=cc)
    # Status panels
    panel_y = screen_y + 28
    draw.rectangle([screen_x+4, panel_y, screen_x+screen_w-4, panel_y+14],
                   fill=(0, 80, 160))
    draw.text((screen_x+8, panel_y+2), "Status: SCANNING  |  Pages: 847  |  Errors: 0",
              fill=(100, 220, 255))
    # Progress bar
    bar_y = panel_y + 20
    draw.rectangle([screen_x+4, bar_y, screen_x+screen_w-4, bar_y+10],
                   fill=(20, 25, 50))
    draw.rectangle([screen_x+4, bar_y, screen_x+4+int((screen_w-8)*0.73), bar_y+10],
                   fill=(0, 160, 100))
    draw.text((screen_x+8, bar_y+12), "73% Complete",
              fill=(150, 200, 255))
    # Booklet list
    list_y = bar_y + 26
    for i, (rid, status, color) in enumerate([
        ("2024-001234", "✓ Complete", (60, 200, 100)),
        ("2024-001235", "✓ Complete", (60, 200, 100)),
        ("2024-001236", "⟳ Scanning", (255, 180, 0)),
        ("2024-001237", "⏳ Pending", (150, 150, 180)),
        ("2024-001238", "⏳ Pending", (150, 150, 180)),
    ]):
        row_y = list_y + i * 18
        if i % 2 == 0:
            draw.rectangle([screen_x+4, row_y, screen_x+screen_w-4, row_y+17],
                           fill=(18, 24, 48))
        draw.text((screen_x+8, row_y+2), rid, fill=(200, 215, 255))
        draw.text((screen_x+120, row_y+2), status, fill=color)

    # ── Glowing accents ───────────────────────────────────────────────────────
    # Blue LED strip on scanner
    for lx in range(sx+10, sx+sw-10, 3):
        brightness = int(180 + 60*math.sin(lx*0.15))
        draw.point((lx, slot_y), fill=(0, brightness, 255))

    # ── Floor reflection ──────────────────────────────────────────────────────
    for dy in range(1, 30):
        alpha_val = max(0, 60 - dy*2)
        draw.line([(sx, sy+sh+dy), (sx+sw, sy+sh+dy)],
                  fill=(30+dy, 35+dy, 55+dy))

    # ── Label overlays ────────────────────────────────────────────────────────
    draw.text((sx+150, sy+sh+10), "High-Speed Document Scanner",
              fill=(100, 160, 255))
    draw.text((490, 335), "Answer Booklet Stack", fill=(100, 160, 255))
    draw.text((mx+40, my+mh+30), "OSM Application", fill=(100, 160, 255))

    # Slight blur for realism
    img = img.filter(ImageFilter.GaussianBlur(0.4))
    return img


def make_dashboard_hero(W_px=900, H_px=400):
    """
    Hero: web-based dashboard in a modern control-room environment
    """
    img = Image.new('RGB', (W_px, H_px), (5, 15, 40))
    draw = ImageDraw.Draw(img)

    # Background gradient
    for y in range(H_px):
        r = int(5 + 15*(y/H_px))
        g = int(15 + 20*(y/H_px))
        b = int(40 + 30*(y/H_px))
        draw.line([(0,y),(W_px,y)], fill=(r,g,b))

    # ── Main dashboard monitor ────────────────────────────────────────────────
    mx, my, mw, mh = 40, 30, 520, 340
    draw.rectangle([mx, my, mx+mw, my+mh], fill=(15, 18, 35))
    draw.rectangle([mx+6, my+6, mx+mw-6, my+mh-6], fill=(8, 12, 28))

    sx, sy = mx+8, my+8
    sw, sh = mw-16, mh-16

    # Nav bar
    draw.rectangle([sx, sy, sx+sw, sy+30], fill=(0, 45, 110))
    draw.text((sx+10, sy+8), "OSM Web Portal  |  Dashboard  |  Booklets  |  Teachers  |  Reports",
              fill=(180, 210, 255))

    # Stat cards row
    card_y = sy + 36
    stats = [
        ("Total Scanned", "12,847", (0, 140, 220)),
        ("Uploaded",      "11,392", (0, 160, 100)),
        ("Assigned",      "8,654",  (200, 140, 0)),
        ("Pending",       "2,738",  (180, 60, 60)),
    ]
    card_w = int((sw - 20) / 4) - 4
    for ci, (label, value, color) in enumerate(stats):
        cx = sx + 5 + ci*(card_w+5)
        draw.rectangle([cx, card_y, cx+card_w, card_y+55], fill=(15, 22, 50))
        draw.rectangle([cx, card_y, cx+card_w, card_y+4], fill=color)
        draw.text((cx+8, card_y+10), label, fill=(140, 170, 220))
        draw.text((cx+8, card_y+28), value, fill=(255, 255, 255))

    # Table header
    table_y = card_y + 65
    draw.rectangle([sx, table_y, sx+sw, table_y+20], fill=(0, 50, 120))
    draw.text((sx+5, table_y+4), "Roll No         Candidate Name        Subject       Status        Assigned To",
              fill=(200, 225, 255))

    # Table rows
    rows = [
        ("2024-10001", "Rahul Kumar",    "Mathematics", "Assigned",  "Dr. Sharma",   (60,200,100)),
        ("2024-10002", "Priya Singh",    "Physics",     "Assigned",  "Prof. Verma",  (60,200,100)),
        ("2024-10003", "Amit Patel",     "Chemistry",   "Uploaded",  "—",            (100,160,255)),
        ("2024-10004", "Sunita Rao",     "Biology",     "Uploaded",  "—",            (100,160,255)),
        ("2024-10005", "Vikram Nair",    "English",     "Pending",   "—",            (220,180,60)),
        ("2024-10006", "Deepa Joshi",    "History",     "Scanning",  "—",            (220,120,60)),
        ("2024-10007", "Rohit Gupta",    "Geography",   "Assigned",  "Dr. Mehta",    (60,200,100)),
        ("2024-10008", "Anita Sharma",   "Economics",   "Assigned",  "Prof. Das",    (60,200,100)),
    ]
    for ri, (roll, name, subj, status, teacher, sc) in enumerate(rows):
        ry = table_y + 22 + ri*20
        bg = (12, 18, 42) if ri%2==0 else (16, 22, 48)
        draw.rectangle([sx, ry, sx+sw, ry+19], fill=bg)
        draw.text((sx+5,  ry+3), roll,    fill=(180,210,255))
        draw.text((sx+90, ry+3), name,    fill=(220,230,255))
        draw.text((sx+220,ry+3), subj,    fill=(180,200,240))
        draw.text((sx+310,ry+3), status,  fill=sc)
        draw.text((sx+390,ry+3), teacher, fill=(160,190,230))

    # ── Side panel: teacher assignment ───────────────────────────────────────
    px2, py2, pw, ph2 = mx+mw+20, my, 240, 340
    draw.rectangle([px2, py2, px2+pw, py2+ph2], fill=(10, 15, 35))
    draw.rectangle([px2, py2, px2+pw, py2+28], fill=(0, 60, 130))
    draw.text((px2+8, py2+8), "Teacher Assignment", fill=(200, 230, 255))

    # Teacher cards
    teachers_data = [
        ("Dr. A. Sharma",    "Mathematics", 48, (60,200,100)),
        ("Prof. R. Verma",   "Physics",     35, (60,180,255)),
        ("Dr. P. Mehta",     "Chemistry",   52, (200,160,60)),
        ("Prof. S. Das",     "Biology",     29, (60,200,180)),
        ("Dr. K. Iyer",      "English",     41, (160,120,255)),
    ]
    for ti, (tname, tsubj, tbooklets, tc) in enumerate(teachers_data):
        ty = py2 + 36 + ti*54
        draw.rectangle([px2+5, ty, px2+pw-5, ty+48], fill=(15, 22, 48))
        draw.rectangle([px2+5, ty, px2+8, ty+48], fill=tc)
        draw.text((px2+14, ty+4), tname, fill=(220, 235, 255))
        draw.text((px2+14, ty+20), tsubj, fill=(140, 170, 220))
        draw.text((px2+14, ty+34), f"{tbooklets} booklets", fill=tc)
        # Mini progress bar
        bar_total = pw - 25
        bar_fill = int(bar_total * min(tbooklets/60, 1.0))
        draw.rectangle([px2+14, ty+44, px2+14+bar_total, ty+47], fill=(20,28,60))
        draw.rectangle([px2+14, ty+44, px2+14+bar_fill, ty+47], fill=tc)

    img = img.filter(ImageFilter.GaussianBlur(0.4))
    return img


def make_feature_icon(label, icon_char, color_tuple, W_px=180, H_px=180):
    """
    Professional feature card icon with gradient background and icon character
    """
    img = Image.new('RGBA', (W_px, H_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Gradient background (top-left to bottom-right)
    r1, g1, b1 = color_tuple
    r2, g2, b2 = max(0,r1-40), max(0,g1-40), max(0,b1-40)
    for y in range(H_px):
        for x in range(W_px):
            ratio = (x + y) / (W_px + H_px)
            r = int(r1 + (r2-r1)*ratio)
            g = int(g1 + (g2-g1)*ratio)
            b = int(b1 + (b2-b1)*ratio)
            img.putpixel((x, y), (r, g, b, 255))

    # Rounded corners (manual)
    corner = 20
    for cx, cy in [(0,0),(W_px-corner,0),(0,H_px-corner),(W_px-corner,H_px-corner)]:
        mask = Image.new('L', (corner, corner), 0)
        mdraw = ImageDraw.Draw(mask)
        # Draw appropriate quarter circle
        if cx == 0 and cy == 0:
            mdraw.ellipse([-corner, -corner, corner, corner], fill=255)
        elif cx != 0 and cy == 0:
            mdraw.ellipse([0, -corner, 2*corner, corner], fill=255)
        elif cx == 0 and cy != 0:
            mdraw.ellipse([-corner, 0, corner, 2*corner], fill=255)
        else:
            mdraw.ellipse([0, 0, 2*corner, 2*corner], fill=255)
        # Blank the corner
        blank = Image.new('RGBA', (corner, corner), (0,0,0,0))
        # Create inverted mask
        inv_mask = Image.eval(mask, lambda p: 255-p)
        for py in range(corner):
            for px2 in range(corner):
                if inv_mask.getpixel((px2,py)) > 128:
                    img.putpixel((cx+px2, cy+py), (0,0,0,0))

    # Subtle glow circle
    glow_r = W_px // 3
    gx, gy = W_px//2, H_px//2 - 10
    for gr in range(glow_r, 0, -1):
        alpha = int(30 * (1 - gr/glow_r))
        draw.ellipse([gx-gr, gy-gr, gx+gr, gy+gr],
                     fill=(255,255,255,alpha))

    # Icon text (large)
    draw.text((W_px//2 - 20, H_px//2 - 40), icon_char,
              fill=(255, 255, 255, 230))

    # Label text
    draw.text((W_px//2 - len(label)*4, H_px - 35), label,
              fill=(255, 255, 255, 255))

    return img.convert('RGB')


def make_workflow_banner(W_px=1200, H_px=90):
    """Workflow process banner with arrows"""
    img = Image.new('RGB', (W_px, H_px), (10, 20, 50))
    draw = ImageDraw.Draw(img)

    # Background
    draw.rectangle([0, 0, W_px, H_px], fill=(8, 15, 40))

    steps = [
        ("📄 Physical\nBooklet",   (0, 100, 200)),
        ("🖨 High-Speed\nScanning", (0, 120, 190)),
        ("✓  Page\nValidation",    (0, 130, 170)),
        ("📋 PDF\nGeneration",     (0, 140, 150)),
        ("☁  Web App\nUpload",     (0, 130, 170)),
        ("👩‍🏫 Teacher\nAssignment",  (0, 120, 190)),
        ("💻 Digital\nEvaluation",  (0, 100, 200)),
    ]
    step_w = W_px // len(steps)
    for i, (label, color) in enumerate(steps):
        x = i * step_w
        # Card
        draw.rectangle([x+4, 5, x+step_w-4, H_px-5], fill=color)
        # Arrow (right side except last)
        if i < len(steps)-1:
            ax = x + step_w - 10
            ay = H_px // 2
            draw.polygon([(ax, ay-12),(ax+14, ay),(ax, ay+12)], fill=(200,230,255))
        # Text
        lines = label.split('\n')
        for li, ln in enumerate(lines):
            draw.text((x + 10, 20 + li*22), ln, fill=(255,255,255))

    return img


def make_ui_mockup_scan(W_px=440, H_px=320):
    """Desktop scanning application UI mockup"""
    img = Image.new('RGB', (W_px, H_px), (12, 18, 40))
    draw = ImageDraw.Draw(img)

    # Title bar
    draw.rectangle([0, 0, W_px, 32], fill=(0, 50, 120))
    draw.text((10, 8), "OSM Scanning Suite – Examination Dept.", fill=(210,230,255))
    for ci, cc in enumerate([(200,60,60),(200,180,0),(60,180,60)]):
        draw.ellipse([W_px-50+ci*16, 10, W_px-40+ci*16, 20], fill=cc)

    # Sidebar
    draw.rectangle([0, 32, 160, H_px], fill=(8, 14, 32))
    menu_items = ["🏠  Dashboard","📄  Scan Booklets","✓   Validate Pages",
                  "📋  PDF Reports","⚙   Settings","❓  Help"]
    for mi, item in enumerate(menu_items):
        my = 42 + mi * 38
        if mi == 1:
            draw.rectangle([0, my-2, 160, my+30], fill=(0, 60, 140))
        draw.text((12, my+6), item, fill=(180,210,255))

    # Main area
    main_x = 162
    # Scan status header
    draw.rectangle([main_x, 32, W_px, 60], fill=(0, 70, 150))
    draw.text((main_x+10, 40), "Active Scan: Batch #B-2024-11  |  Scanner: Fujitsu fi-7900",
              fill=(180,230,255))

    # Progress area
    draw.rectangle([main_x+8, 68, W_px-8, 90], fill=(15, 22, 50))
    draw.text((main_x+12, 72), "Overall Progress:", fill=(160,190,240))
    draw.rectangle([main_x+8, 84, W_px-8, 90], fill=(20, 28, 60))
    draw.rectangle([main_x+8, 84, main_x+8+int((W_px-main_x-16)*0.65), 90],
                   fill=(0,160,100))

    # Page validation table
    table_y = 96
    draw.rectangle([main_x+4, table_y, W_px-4, table_y+18], fill=(0,50,110))
    draw.text((main_x+8, table_y+3), "Booklet ID    Pages  Missing  Duplicates  Status",
              fill=(200,225,255))
    scan_rows = [
        ("B-2024-11-001","24","—","—","✓ OK"),
        ("B-2024-11-002","24","—","—","✓ OK"),
        ("B-2024-11-003","22","2","—","⚠ Warning"),
        ("B-2024-11-004","24","—","—","✓ OK"),
        ("B-2024-11-005","24","—","1","⚠ Warning"),
        ("B-2024-11-006","24","—","—","✓ OK"),
        ("B-2024-11-007","23","1","—","⚠ Warning"),
        ("B-2024-11-008","24","—","—","✓ OK"),
    ]
    for ri, row in enumerate(scan_rows):
        ry = table_y + 20 + ri*22
        bg = (12,18,42) if ri%2==0 else (16,22,48)
        draw.rectangle([main_x+4, ry, W_px-4, ry+21], fill=bg)
        bid, pages, miss, dup, stat = row
        col = (60,200,100) if "OK" in stat else (220,160,0)
        draw.text((main_x+8,  ry+4), bid,   fill=(180,210,255))
        draw.text((main_x+120, ry+4), pages, fill=(200,220,255))
        draw.text((main_x+160, ry+4), miss,  fill=(220,100,100) if miss!="—" else (120,140,180))
        draw.text((main_x+205, ry+4), dup,   fill=(220,100,100) if dup!="—" else (120,140,180))
        draw.text((main_x+245, ry+4), stat,  fill=col)

    # Status bar
    draw.rectangle([0, H_px-22, W_px, H_px], fill=(0, 40, 100))
    draw.text((8, H_px-16), "Scanner: Connected  |  Speed: 120 ppm  |  Total: 847 pages  |  Errors: 2",
              fill=(150,200,255))

    img = img.filter(ImageFilter.GaussianBlur(0.3))
    return img


def make_ui_mockup_web(W_px=440, H_px=320):
    """Web dashboard UI mockup"""
    img = Image.new('RGB', (W_px, H_px), (245, 247, 252))
    draw = ImageDraw.Draw(img)

    # Top nav bar (dark)
    draw.rectangle([0, 0, W_px, 36], fill=(10, 30, 80))
    draw.text((12, 10), "OSM Web Portal", fill=(255,255,255))
    for item in [("Dashboard", 160), ("Booklets", 240), ("Teachers", 320), ("Reports", 400)]:
        draw.text((item[1], 12), item[0], fill=(180,210,255))

    # Side nav
    draw.rectangle([0, 36, 120, H_px], fill=(15, 25, 60))
    nav_items = ["📊 Overview","📁 Booklets","👩 Teachers","📋 Reports","⚙ Settings"]
    for ni, nitem in enumerate(nav_items):
        ny = 46 + ni*42
        if ni == 1:
            draw.rectangle([0, ny, 120, ny+36], fill=(0,60,140))
        draw.text((8, ny+10), nitem, fill=(180,210,255))

    # Main content
    cx = 124
    # Stats
    s_items = [("Scanned","12,847",(0,120,200)),("Uploaded","11,392",(0,160,100)),
               ("Assigned","8,654",(200,140,0))]
    card_w2 = int((W_px-cx-16) / 3) - 4
    for si, (sl, sv, sc) in enumerate(s_items):
        scx = cx + 4 + si*(card_w2+4)
        draw.rectangle([scx, 42, scx+card_w2, 42+50], fill=(255,255,255))
        draw.rectangle([scx, 42, scx+card_w2, 42+4], fill=sc)
        draw.text((scx+6, 50), sl, fill=(80,100,140))
        draw.text((scx+6, 64), sv, fill=(20,30,60))

    # Assignment table
    at_y = 100
    draw.rectangle([cx, at_y, W_px-4, at_y+18], fill=(0, 50, 120))
    draw.text((cx+4, at_y+4), "Teacher          Subject      Assigned  Evaluated",
              fill=(220,235,255))
    t_rows = [
        ("Dr. Sharma",   "Mathematics","48","32"),
        ("Prof. Verma",  "Physics",    "35","35"),
        ("Dr. Mehta",    "Chemistry",  "52","10"),
        ("Prof. Das",    "Biology",    "29","29"),
        ("Dr. Iyer",     "English",    "41","20"),
        ("Dr. Kapoor",   "History",    "38","38"),
        ("Prof. Rajan",  "Geography",  "33","15"),
    ]
    for ri, (tn, ts, ta, te) in enumerate(t_rows):
        ry = at_y + 20 + ri*22
        bg = (248,250,255) if ri%2==0 else (240,244,252)
        draw.rectangle([cx, ry, W_px-4, ry+20], fill=bg)
        draw.text((cx+4,  ry+4), tn, fill=(20,40,90))
        draw.text((cx+100, ry+4), ts, fill=(40,60,120))
        draw.text((cx+195, ry+4), ta, fill=(0,100,180))
        pct = int(te)/int(ta) if int(ta)>0 else 0
        pc = (0,160,80) if pct>=1.0 else (200,140,0) if pct>0.5 else (180,60,60)
        draw.text((cx+245, ry+4), f"{te}/{ta}", fill=pc)

    # Footer
    draw.rectangle([0, H_px-20, W_px, H_px], fill=(10,25,65))
    draw.text((8, H_px-14), "OSM Web Portal v3.1  |  Logged in as: Admin",
              fill=(150,180,230))

    img = img.filter(ImageFilter.GaussianBlur(0.3))
    return img


# ═══════════════════════════════════════════════════════════════════════════════
# SLIDE BUILDERS
# ═══════════════════════════════════════════════════════════════════════════════

def set_gradient_bg(slide, prs, color1, color2):
    """Set a two-tone gradient slide background via XML."""
    # We'll use a full-slide rectangle instead (simpler/more reliable)
    bg_shape = add_rect(slide, 0, 0, W, H, fill_color=color1)
    # Overlay darker gradient strip at bottom
    overlay = add_rect(slide, 0, int(H*0.65), W, int(H*0.35), fill_color=color2)


def add_divider_line(slide, y, color=LIGHT_BLUE, width_frac=0.9):
    left_margin = W * (1 - width_frac) / 2
    line_w = W * width_frac
    shape = slide.shapes.add_shape(1, int(left_margin), y, int(line_w), Inches(0.01))
    solid_fill(shape, color)
    no_line(shape)


def build_slide1(slide, prs):
    """PAGE 1: Intelligent Answer Booklet Scanning System"""
    # ── Background ────────────────────────────────────────────────────────────
    bg = add_rect(slide, 0, 0, W, H, fill_color=NAVY)

    # Subtle accent strip (top)
    top_strip = add_rect(slide, 0, 0, W, Inches(0.06), fill_color=BLUE)

    # ── Header Section ────────────────────────────────────────────────────────
    header_h = Inches(1.35)
    header_bg = add_rect(slide, 0, 0, W, header_h, fill_color=STEEL)

    # Govt emblem placeholder (circle)
    emblem = slide.shapes.add_shape(9, Inches(0.15), Inches(0.1),
                                    Inches(0.9), Inches(0.9))
    solid_fill(emblem, BLUE)
    no_line(emblem)

    # Logo text
    add_textbox(slide, Inches(1.15), Inches(0.08), Inches(3), Inches(0.45),
                "OSM SUITE", font_size=18, bold=True, color=WHITE,
                font_name="Calibri")
    add_textbox(slide, Inches(1.15), Inches(0.5), Inches(4), Inches(0.35),
                "Examination Technology Division", font_size=9,
                color=RGBColor(0xAA, 0xCC, 0xFF), font_name="Calibri")

    # Page badge
    badge = add_rounded_rect(slide, Inches(11.9), Inches(0.15), Inches(1.2),
                              Inches(0.45), fill_color=GOLD)
    add_textbox(slide, Inches(11.9), Inches(0.17), Inches(1.2), Inches(0.4),
                "PAGE 1 of 2", font_size=9, bold=True,
                color=DARK_TEXT, align=PP_ALIGN.CENTER)

    # Main heading
    add_textbox(slide, Inches(0.3), Inches(0.08), Inches(8.5), Inches(0.6),
                "Smart OSM Scanning Software", font_size=26, bold=True,
                color=WHITE, font_name="Calibri", align=PP_ALIGN.CENTER)
    add_textbox(slide, Inches(0.3), Inches(0.65), Inches(8.5), Inches(0.4),
                "High-Speed Answer Booklet Digitization with Intelligent Page Validation",
                font_size=11, color=RGBColor(0xAA, 0xCC, 0xFF),
                font_name="Calibri", align=PP_ALIGN.CENTER)

    # ── Hero Image + UI mockup ────────────────────────────────────────────────
    hero_y = Inches(1.4)
    hero_w = Inches(5.6)
    hero_h = Inches(2.6)

    hero_img = make_scanner_hero(W_px=840, H_px=390)
    pil_to_slide(slide, hero_img, Inches(0.2), hero_y, hero_w, hero_h)

    # UI Mockup beside hero
    ui_img = make_ui_mockup_scan(W_px=660, H_px=390)
    pil_to_slide(slide, ui_img, Inches(6.1), hero_y, Inches(5.0), hero_h)

    # Hero label bar
    label_bar = add_rect(slide, Inches(0.2), hero_y + hero_h,
                         hero_w, Inches(0.22), fill_color=BLUE)
    add_textbox(slide, Inches(0.2), hero_y + hero_h, hero_w, Inches(0.22),
                "High-Speed Industrial Scanner  |  Live Scanning Environment  |  Real-time Monitoring",
                font_size=7.5, color=WHITE, align=PP_ALIGN.CENTER)

    # UI label bar
    label_bar2 = add_rect(slide, Inches(6.1), hero_y + hero_h,
                          Inches(5.0), Inches(0.22), fill_color=STEEL)
    add_textbox(slide, Inches(6.1), hero_y + hero_h, Inches(5.0), Inches(0.22),
                "OSM Scanning Application — Live Desktop Interface",
                font_size=7.5, color=WHITE, align=PP_ALIGN.CENTER)

    # Thin divider
    add_divider_line(slide, int(hero_y + hero_h + Inches(0.28)))

    # ── Feature Cards Row ──────────────────────────────────────────────────────
    features = [
        {
            "num": "01",
            "title": "High-Speed Document Scanning",
            "icon": "🖨",
            "color": (0, 80, 180),
            "points": [
                "Direct integration with professional scanner machines",
                "Supports bulk answer booklet scanning operations",
                "Efficient handling of large examination volumes",
                "Smooth, continuous & uninterrupted scanning",
            ]
        },
        {
            "num": "02",
            "title": "Intelligent Page Number Validation",
            "icon": "✓",
            "color": (0, 120, 60),
            "points": [
                "Auto-detects and validates printed page numbers",
                "Identifies missing pages and duplicate pages",
                "Detects incorrect page sequences accurately",
                "Ensures completeness of every answer booklet",
            ]
        },
        {
            "num": "03",
            "title": "Automated PDF Generation",
            "icon": "📋",
            "color": (140, 80, 0),
            "points": [
                "Converts scanned answer sheets into individual PDFs",
                "Generates candidate-wise PDF documents automatically",
                "Maintains page sequence and document integrity",
                "Organizes scanned files for further processing",
            ]
        },
        {
            "num": "04",
            "title": "Scanning Quality & Error Management",
            "icon": "⚙",
            "color": (140, 0, 80),
            "points": [
                "Identifies scanning errors and invalid pages instantly",
                "Supports rescanning of incorrect or missing pages",
                "Provides scanning progress and validation status",
                "Maintains accurate and auditable scanning records",
            ]
        },
    ]

    card_top = Inches(4.35)
    card_h = Inches(2.95)
    card_w = Inches(3.1)
    gap = Inches(0.1)
    total_w = 4 * card_w + 3 * gap
    start_x = (W - total_w) / 2

    for fi, feat in enumerate(features):
        cx = start_x + fi * (card_w + gap)
        # Card background
        card = add_rounded_rect(slide, cx, card_top, card_w, card_h,
                                fill_color=STEEL, adj=0.05)
        solid_fill(card, RGBColor(0x0E, 0x2A, 0x55))

        # Accent top bar
        r, g, b = feat["color"]
        accent = add_rect(slide, cx, card_top, card_w, Inches(0.07),
                          fill_color=RGBColor(r, g, b))

        # Number badge
        num_badge = add_rect(slide, cx + Inches(0.08), card_top + Inches(0.1),
                             Inches(0.4), Inches(0.4),
                             fill_color=RGBColor(r, g, b))
        add_textbox(slide, cx + Inches(0.08), card_top + Inches(0.1),
                    Inches(0.4), Inches(0.4),
                    feat["num"], font_size=11, bold=True, color=WHITE,
                    align=PP_ALIGN.CENTER)

        # Icon
        add_textbox(slide, cx + Inches(0.55), card_top + Inches(0.08),
                    Inches(0.5), Inches(0.4),
                    feat["icon"], font_size=18, color=WHITE)

        # Title
        add_textbox(slide, cx + Inches(0.08), card_top + Inches(0.52),
                    card_w - Inches(0.16), Inches(0.5),
                    feat["title"], font_size=10, bold=True,
                    color=WHITE, wrap=True)

        # Divider
        div = add_rect(slide, cx + Inches(0.08), card_top + Inches(1.08),
                       card_w - Inches(0.16), Inches(0.015),
                       fill_color=RGBColor(r, g, b))

        # Bullet points
        for pi, point in enumerate(feat["points"]):
            add_textbox(slide, cx + Inches(0.14), card_top + Inches(1.15 + pi * 0.4),
                        card_w - Inches(0.22), Inches(0.4),
                        f"▸  {point}", font_size=8, color=RGBColor(0xCC, 0xDD, 0xFF),
                        wrap=True)

    # ── Footer ────────────────────────────────────────────────────────────────
    footer = add_rect(slide, 0, H - Inches(0.28), W, Inches(0.28),
                      fill_color=RGBColor(0x04, 0x0E, 0x24))
    add_textbox(slide, Inches(0.2), H - Inches(0.28), Inches(6), Inches(0.28),
                "On-Screen Marking (OSM) Scanning Software  |  Examination Technology Division",
                font_size=7, color=MID_GRAY)
    add_textbox(slide, Inches(10), H - Inches(0.28), Inches(3.1), Inches(0.28),
                "Confidential  |  Official Use Only  |  Page 1 of 2",
                font_size=7, color=MID_GRAY, align=PP_ALIGN.RIGHT)


def build_slide2(slide, prs):
    """PAGE 2: Digital Answer Booklet Management & Teacher Assignment"""
    # ── Background ────────────────────────────────────────────────────────────
    bg = add_rect(slide, 0, 0, W, H, fill_color=NAVY)
    top_strip = add_rect(slide, 0, 0, W, Inches(0.06), fill_color=GOLD)

    # ── Header ────────────────────────────────────────────────────────────────
    header_h = Inches(1.35)
    header_bg = add_rect(slide, 0, 0, W, header_h,
                         fill_color=RGBColor(0x0A, 0x28, 0x55))

    # Emblem
    emblem = slide.shapes.add_shape(9, Inches(0.15), Inches(0.1),
                                    Inches(0.9), Inches(0.9))
    solid_fill(emblem, RGBColor(0xE8, 0xA0, 0x00))
    no_line(emblem)

    add_textbox(slide, Inches(1.15), Inches(0.08), Inches(3), Inches(0.45),
                "OSM SUITE", font_size=18, bold=True, color=WHITE,
                font_name="Calibri")
    add_textbox(slide, Inches(1.15), Inches(0.5), Inches(4), Inches(0.35),
                "Examination Technology Division", font_size=9,
                color=RGBColor(0xAA, 0xCC, 0xFF), font_name="Calibri")

    badge = add_rounded_rect(slide, Inches(11.9), Inches(0.15), Inches(1.2),
                              Inches(0.45), fill_color=LIGHT_BLUE)
    add_textbox(slide, Inches(11.9), Inches(0.17), Inches(1.2), Inches(0.4),
                "PAGE 2 of 2", font_size=9, bold=True,
                color=WHITE, align=PP_ALIGN.CENTER)

    add_textbox(slide, Inches(0.3), Inches(0.08), Inches(8.5), Inches(0.6),
                "Seamless Digital Evaluation Workflow", font_size=26, bold=True,
                color=WHITE, font_name="Calibri", align=PP_ALIGN.CENTER)
    add_textbox(slide, Inches(0.3), Inches(0.65), Inches(8.5), Inches(0.4),
                "From Physical Answer Booklets to Digital Teacher Assignment",
                font_size=11, color=RGBColor(0xAA, 0xCC, 0xFF),
                font_name="Calibri", align=PP_ALIGN.CENTER)

    # ── Workflow Banner ───────────────────────────────────────────────────────
    wf_img = make_workflow_banner(W_px=1280, H_px=70)
    pil_to_slide(slide, wf_img, Inches(0.1), Inches(1.38), W - Inches(0.2), Inches(0.65))

    # ── Hero Images ───────────────────────────────────────────────────────────
    hero_y = Inches(2.1)
    hero_h = Inches(2.5)

    dashboard_img = make_dashboard_hero(W_px=840, H_px=375)
    pil_to_slide(slide, dashboard_img, Inches(0.2), hero_y, Inches(5.5), hero_h)

    web_ui_img = make_ui_mockup_web(W_px=660, H_px=375)
    pil_to_slide(slide, web_ui_img, Inches(6.0), hero_y, Inches(5.1), hero_h)

    # Hero label bars
    label_bar = add_rect(slide, Inches(0.2), hero_y + hero_h,
                         Inches(5.5), Inches(0.22), fill_color=RGBColor(0x0A, 0x28, 0x55))
    add_textbox(slide, Inches(0.2), hero_y + hero_h, Inches(5.5), Inches(0.22),
                "Examination Control Room  |  Digital Booklet Management Dashboard",
                font_size=7.5, color=WHITE, align=PP_ALIGN.CENTER)

    label_bar2 = add_rect(slide, Inches(6.0), hero_y + hero_h,
                          Inches(5.1), Inches(0.22),
                          fill_color=RGBColor(0x0A, 0x28, 0x55))
    add_textbox(slide, Inches(6.0), hero_y + hero_h, Inches(5.1), Inches(0.22),
                "OSM Web Portal  |  Teacher-wise Assignment Dashboard",
                font_size=7.5, color=WHITE, align=PP_ALIGN.CENTER)

    add_divider_line(slide, int(hero_y + hero_h + Inches(0.28)),
                     color=GOLD)

    # ── Feature Cards ─────────────────────────────────────────────────────────
    features = [
        {
            "num": "05",
            "title": "Secure PDF Upload & Transfer",
            "icon": "☁",
            "color": (0, 100, 180),
            "points": [
                "Automatically transfers PDFs to the web application",
                "Maintains candidate-wise document organization",
                "Reliable document upload and secure cloud storage",
                "Smooth desktop-to-web application communication",
            ]
        },
        {
            "num": "06",
            "title": "Centralized Web-Based Dashboard",
            "icon": "📊",
            "color": (0, 130, 90),
            "points": [
                "View all scanned booklets in one unified place",
                "Monitor scanning and upload status in real time",
                "Search candidates by registration or roll number",
                "Track booklet processing and availability status",
            ]
        },
        {
            "num": "07",
            "title": "Intelligent Booklet Assignment",
            "icon": "👩‍🏫",
            "color": (160, 90, 0),
            "points": [
                "Assign digital booklets to designated teachers",
                "Manage teacher-wise booklet allocation efficiently",
                "Monitor assigned and pending booklet queues",
                "Maintain complete assignment records for admin",
            ]
        },
        {
            "num": "08",
            "title": "Complete Evaluation Workflow Monitoring",
            "icon": "📈",
            "color": (100, 0, 140),
            "points": [
                "Track complete journey from scanning to assignment",
                "Monitor booklet processing status at every stage",
                "Maintain transparent administrative records",
                "Improve evaluation efficiency and accountability",
            ]
        },
    ]

    card_top = Inches(4.72)
    card_h = Inches(2.6)
    card_w = Inches(3.1)
    gap = Inches(0.1)
    total_w = 4 * card_w + 3 * gap
    start_x = (W - total_w) / 2

    for fi, feat in enumerate(features):
        cx = start_x + fi * (card_w + gap)
        card = add_rounded_rect(slide, cx, card_top, card_w, card_h,
                                fill_color=RGBColor(0x0A, 0x20, 0x48), adj=0.05)
        solid_fill(card, RGBColor(0x0A, 0x20, 0x48))

        r, g, b = feat["color"]
        accent = add_rect(slide, cx, card_top, card_w, Inches(0.07),
                          fill_color=RGBColor(r, g, b))

        num_badge = add_rect(slide, cx + Inches(0.08), card_top + Inches(0.1),
                             Inches(0.4), Inches(0.4),
                             fill_color=RGBColor(r, g, b))
        add_textbox(slide, cx + Inches(0.08), card_top + Inches(0.1),
                    Inches(0.4), Inches(0.4),
                    feat["num"], font_size=11, bold=True, color=WHITE,
                    align=PP_ALIGN.CENTER)

        add_textbox(slide, cx + Inches(0.55), card_top + Inches(0.08),
                    Inches(0.5), Inches(0.4),
                    feat["icon"], font_size=18, color=WHITE)

        add_textbox(slide, cx + Inches(0.08), card_top + Inches(0.52),
                    card_w - Inches(0.16), Inches(0.5),
                    feat["title"], font_size=10, bold=True,
                    color=WHITE, wrap=True)

        div = add_rect(slide, cx + Inches(0.08), card_top + Inches(1.05),
                       card_w - Inches(0.16), Inches(0.015),
                       fill_color=RGBColor(r, g, b))

        for pi, point in enumerate(feat["points"]):
            add_textbox(slide, cx + Inches(0.14), card_top + Inches(1.12 + pi * 0.36),
                        card_w - Inches(0.22), Inches(0.38),
                        f"▸  {point}", font_size=8,
                        color=RGBColor(0xCC, 0xDD, 0xFF), wrap=True)

    # ── Footer ────────────────────────────────────────────────────────────────
    footer = add_rect(slide, 0, H - Inches(0.28), W, Inches(0.28),
                      fill_color=RGBColor(0x04, 0x0E, 0x24))
    add_textbox(slide, Inches(0.2), H - Inches(0.28), Inches(6), Inches(0.28),
                "On-Screen Marking (OSM) Scanning Software  |  Digital Evaluation Workflow",
                font_size=7, color=MID_GRAY)
    add_textbox(slide, Inches(10), H - Inches(0.28), Inches(3.1), Inches(0.28),
                "Confidential  |  Official Use Only  |  Page 2 of 2",
                font_size=7, color=MID_GRAY, align=PP_ALIGN.RIGHT)


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════════════════════

def main():
    prs = Presentation()
    prs.slide_width  = W
    prs.slide_height = H

    blank_layout = prs.slide_layouts[6]  # Completely blank

    # Slide 1
    slide1 = prs.slides.add_slide(blank_layout)
    build_slide1(slide1, prs)
    print("Slide 1 built.")

    # Slide 2
    slide2 = prs.slides.add_slide(blank_layout)
    build_slide2(slide2, prs)
    print("Slide 2 built.")

    out_path = r"s:\osmtest\OSM_Scanning_Software_Showcase.pptx"
    prs.save(out_path)
    print(f"\nSaved: {out_path}")


if __name__ == "__main__":
    main()
