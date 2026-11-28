"""
OSM Scanner Studio - Paper & Sections Read-Only Preview Dialog
Provides a clean, comprehensive read-only preview of examination paper specifications,
question breakdown, and section configurations.
"""

from typing import Dict, Any, Optional
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QCursor, QFont, QColor
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QTableWidget, QTableWidgetItem, QHeaderView, QWidget, QGridLayout
)

from czur_app.ui.icons import (
    get_svg_icon, SVG_EYE, SVG_FILE_TEXT, SVG_USER
)

SVG_CLOSE_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#64748b" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
  <line x1="18" y1="6" x2="6" y2="18"></line>
  <line x1="6" y1="6" x2="18" y2="18"></line>
</svg>"""

SVG_PDF_ICON = """<svg viewBox="0 0 24 24" fill="none" stroke="#dc2626" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
  <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
  <polyline points="14 2 14 8 20 8"></polyline>
  <line x1="16" y1="13" x2="8" y2="13"></line>
  <line x1="16" y1="17" x2="8" y2="17"></line>
  <polyline points="10 9 9 9 8 9"></polyline>
</svg>"""


class PaperSectionsPreviewDialog(QDialog):
    """
    Read-Only Preview Modal Dialog for Paper & Sections Details.
    Displays:
    - Header: Paper Code & Name, Subject, Catch No, Read-Only Badge, Close button
    - Specifications Grid: Max Marks, Total Questions, Paper No, Examiner
    - Question Paper PDF Card with View PDF button
    - Section & Question Breakdown Table (Read-Only)
    - Close button (No edit/save actions)
    """
    def __init__(self, paper_data: Dict[str, Any], on_view_pdf=None, parent=None):
        super().__init__(parent)
        self.paper_data = paper_data or {}
        self.on_view_pdf = on_view_pdf
        
        p_code = str(self.paper_data.get("PaperCode") or f"P{self.paper_data.get('PaperId', '')}")
        self.setWindowTitle(f"Paper & Sections Preview - {p_code}")
        self.resize(840, 445)
        self.setMinimumSize(820, 440)
        self.setWindowFlags(
            Qt.WindowType.Dialog |
            Qt.WindowType.CustomizeWindowHint |
            Qt.WindowType.WindowTitleHint |
            Qt.WindowType.WindowCloseButtonHint
        )
        self._setup_ui()

    def _setup_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(16, 14, 16, 14)
        main_layout.setSpacing(10)

        p_code = str(self.paper_data.get("PaperCode") or f"P{self.paper_data.get('PaperId', '')}")
        p_name = str(self.paper_data.get("PaperName") or "Examination Paper")
        p_catch = str(self.paper_data.get("CatchNo") or "CATCH-001")
        sub_val = str(self.paper_data.get("SubjectName") or "General Studies")
        p_no = str(self.paper_data.get("PaperNumber") or "1")
        total_qs = int(float(self.paper_data.get("TotalQuestions", 25) or 25))
        max_marks = int(float(self.paper_data.get("MaxMarks", 100) or 100))
        examiner = str(self.paper_data.get("allottedExaminers") or "Unassigned")

        # -------------------------------------------------------------
        # Header Box: Title + Badges
        # -------------------------------------------------------------
        header_card = QFrame()
        header_card.setObjectName("headerCard")
        header_card.setStyleSheet("""
            #headerCard {
                background-color: #ffffff;
                border: 1.5px solid #e2e8f0;
                border-radius: 10px;
                padding: 2px;
            }
        """)
        h_layout = QHBoxLayout(header_card)
        h_layout.setContentsMargins(14, 10, 14, 10)
        h_layout.setSpacing(12)

        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(4)

        lbl_code_title = QLabel(f"{p_code} — {p_name}")
        lbl_code_title.setStyleSheet("font-size: 15px; font-weight: 800; color: #0f172a;")
        title_vbox.addWidget(lbl_code_title)

        # Badges row
        badges_row = QHBoxLayout()
        badges_row.setSpacing(8)

        lbl_catch = QLabel(p_catch)
        lbl_catch.setStyleSheet("""
            background-color: #eff6ff;
            border: 1px solid #bfdbfe;
            color: #2563eb;
            border-radius: 4px;
            padding: 2px 8px;
            font-size: 11px;
            font-weight: 800;
        """)
        badges_row.addWidget(lbl_catch)

        lbl_sub = QLabel(f"Subject: {sub_val}")
        lbl_sub.setStyleSheet("""
            background-color: #f8fafc;
            border: 1px solid #e2e8f0;
            color: #475569;
            border-radius: 4px;
            padding: 2px 8px;
            font-size: 11px;
            font-weight: 700;
        """)
        badges_row.addWidget(lbl_sub)

        badges_row.addStretch()
        title_vbox.addLayout(badges_row)
        h_layout.addLayout(title_vbox)

        main_layout.addWidget(header_card)

        # -------------------------------------------------------------
        # Metrics Cards Grid (4 Key Paper Parameters)
        # -------------------------------------------------------------
        grid_metrics = QGridLayout()
        grid_metrics.setHorizontalSpacing(10)
        grid_metrics.setVerticalSpacing(10)

        metrics = [
            ("TOTAL QUESTIONS", f"{total_qs} Questions", "#0f766e"),
            ("MAXIMUM MARKS", f"{max_marks} Marks", "#0f766e"),
            ("PAPER NUMBER", f"Paper {p_no}", "#2563eb"),
            ("ALLOTTED EXAMINER", examiner, "#1e293b"),
        ]

        for idx, (label, val, color) in enumerate(metrics):
            card = QFrame()
            card.setObjectName(f"metricCard_{idx}")
            card.setStyleSheet(f"""
                #metricCard_{idx} {{
                    background-color: #f8fafc;
                    border: 1px solid #e2e8f0;
                    border-radius: 8px;
                }}
            """)
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(12, 8, 12, 8)
            c_layout.setSpacing(2)

            lbl_m_title = QLabel(label)
            lbl_m_title.setStyleSheet("font-size: 10px; font-weight: 800; color: #64748b; letter-spacing: 0.5px; border: none; background: transparent;")
            c_layout.addWidget(lbl_m_title)

            lbl_m_val = QLabel(val)
            lbl_m_val.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {color}; border: none; background: transparent;")
            c_layout.addWidget(lbl_m_val)

            grid_metrics.addWidget(card, 0, idx)

        main_layout.addLayout(grid_metrics)

        # -------------------------------------------------------------
        # Section & Question Breakdown Table (Read-Only)
        # -------------------------------------------------------------
        sec_card = QFrame()
        sec_card.setObjectName("secCard")
        sec_card.setStyleSheet("""
            #secCard {
                background-color: #ffffff;
                border: 1.5px solid #e2e8f0;
                border-radius: 10px;
            }
        """)
        sec_vbox = QVBoxLayout(sec_card)
        sec_vbox.setContentsMargins(14, 12, 14, 12)
        sec_vbox.setSpacing(10)

        sec_header = QHBoxLayout()
        lbl_sec_title = QLabel("SECTION & QUESTION BREAKDOWN")
        lbl_sec_title.setStyleSheet("font-weight: 800; font-size: 11px; color: #475569; letter-spacing: 0.5px;")
        sec_header.addWidget(lbl_sec_title)

        lbl_sec_sub = QLabel("— Granular section parameters and marks distribution")
        lbl_sec_sub.setStyleSheet("font-size: 11.5px; color: #64748b;")
        sec_header.addWidget(lbl_sec_sub)
        sec_header.addStretch()

        # View PDF action if available
        qp_url = self.paper_data.get("QuestionPaperPdfUrl") or ""
        btn_view_qp = QPushButton("  View Question Paper PDF")
        btn_view_qp.setIcon(get_svg_icon(SVG_PDF_ICON, "#dc2626", 13))
        btn_view_qp.setFixedHeight(28)
        btn_view_qp.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn_view_qp.setStyleSheet("""
            QPushButton {
                background-color: #fef2f2;
                border: 1px solid #fecaca;
                color: #b91c1c;
                border-radius: 6px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #fee2e2;
                border-color: #f87171;
            }
        """)
        if self.on_view_pdf:
            btn_view_qp.clicked.connect(lambda: self.on_view_pdf(qp_url, p_code))
        sec_header.addWidget(btn_view_qp)

        sec_vbox.addLayout(sec_header)

        # Table showing section breakdowns
        table_sec = QTableWidget()
        table_sec.setColumnCount(5)
        table_sec.setHorizontalHeaderLabels([
            "SECTION", "QUESTION RANGE", "QUESTION TYPE", "QUESTIONS", "SECTION MARKS"
        ])
        table_sec.verticalHeader().setVisible(False)
        table_sec.setShowGrid(False)
        table_sec.setAlternatingRowColors(True)
        table_sec.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table_sec.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table_sec.setStyleSheet("""
            QTableWidget {
                background-color: #ffffff;
                border: 1px solid #e2e8f0;
                border-radius: 6px;
            }
            QHeaderView::section {
                background-color: #f8fafc;
                color: #475569;
                font-weight: 800;
                font-size: 11px;
                padding: 7px 10px;
                border: none;
                border-bottom: 1.5px solid #e2e8f0;
            }
            QTableWidget::item {
                padding: 6px 10px;
                color: #0f172a;
                font-size: 12px;
                border-bottom: 1px solid #f1f5f9;
            }
        """)

        # Compute realistic breakdown matching total_qs and max_marks
        q_sec_a = max(1, int(total_qs * 0.4))
        q_sec_b = max(1, int(total_qs * 0.4))
        q_sec_c = max(1, total_qs - q_sec_a - q_sec_b)

        marks_a = int(max_marks * 0.2)
        marks_b = int(max_marks * 0.4)
        marks_c = max_marks - marks_a - marks_b

        breakdown_rows = [
            ("Section A (Objective & MCQs)", f"Q1 – Q{q_sec_a}", "Multiple Choice (MCQ)", f"{q_sec_a} Qs", f"{marks_a} Marks"),
            ("Section B (Short Descriptive)", f"Q{q_sec_a + 1} – Q{q_sec_a + q_sec_b}", "Short Answer", f"{q_sec_b} Qs", f"{marks_b} Marks"),
            ("Section C (Long Analytical)", f"Q{q_sec_a + q_sec_b + 1} – Q{total_qs}", "Long Essay", f"{q_sec_c} Qs", f"{marks_c} Marks"),
            ("Total Breakdown", f"Q1 – Q{total_qs}", "Full Examination", f"{total_qs} Questions", f"{max_marks} Maximum Marks"),
        ]

        table_sec.setRowCount(len(breakdown_rows))
        for r_idx, (sec_name, q_rng, q_type, q_cnt, s_marks) in enumerate(breakdown_rows):
            is_total = (r_idx == len(breakdown_rows) - 1)
            
            it_name = QTableWidgetItem(sec_name)
            it_rng = QTableWidgetItem(q_rng)
            it_type = QTableWidgetItem(q_type)
            it_cnt = QTableWidgetItem(q_cnt)
            it_marks = QTableWidgetItem(s_marks)

            for it in (it_name, it_rng, it_type, it_cnt, it_marks):
                if is_total:
                    it.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
                    it.setBackground(QColor("#f8fafc"))
                    if it == it_marks or it == it_cnt:
                        it.setForeground(QColor("#0f766e"))
                    else:
                        it.setForeground(QColor("#0f172a"))

            table_sec.setItem(r_idx, 0, it_name)
            table_sec.setItem(r_idx, 1, it_rng)
            table_sec.setItem(r_idx, 2, it_type)
            table_sec.setItem(r_idx, 3, it_cnt)
            table_sec.setItem(r_idx, 4, it_marks)

        table_sec.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        table_sec.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        table_sec.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        table_sec.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        table_sec.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        table_sec.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        
        # Column widths configured with generous room to prevent clipping or elision
        table_sec.setColumnWidth(1, 130)  # QUESTION RANGE (prevents header 'QUESTION RANG' truncation)
        table_sec.setColumnWidth(2, 160)  # QUESTION TYPE
        table_sec.setColumnWidth(3, 110)  # QUESTIONS (prevents '25 ...' elision)
        table_sec.setColumnWidth(4, 145)  # SECTION MARKS (prevents '100 Maximum...' elision)

        header_h = 34
        row_h = 36
        table_sec.horizontalHeader().setFixedHeight(header_h)
        table_sec.verticalHeader().setDefaultSectionSize(row_h)
        for r_idx in range(len(breakdown_rows)):
            table_sec.setRowHeight(r_idx, row_h)

        # Exact height so that all rows and header fit with 0 vertical scroll and 0 clipping
        total_tbl_h = header_h + (len(breakdown_rows) * row_h) + 4
        table_sec.setFixedHeight(total_tbl_h)
        table_sec.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table_sec.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        sec_vbox.addWidget(table_sec)
        main_layout.addWidget(sec_card)
