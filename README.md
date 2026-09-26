# CZUR Scanner Studio - Python Desktop Controller & Processing Suite

A modern, high-performance Python desktop application to control and integrate CZUR book & document scanners using the **CZUR Open SDK** (`C:\Program Files\CZUR\sdk-open`).

---

## 🌟 Key Features

1. **CZUR SDK Daemon & Hardware Integration**:
   - Communicates with CZUR Open SDK Daemon (`sdk_open_app.exe`) via high-speed **JSON-RPC 2.0 Command WebSocket** (`ws://127.0.0.1:17090`).
   - High-FPS **Live Video Stream WebSocket** (`ws://127.0.0.1:17091`) with MJPEG binary decoding and real-time metadata.
   - Direct C-API bridge to native CZUR provider libraries (`sdk_private_providers.dll`) and computer vision algorithms (`czcv_scan.dll`).
   - DirectShow / OpenCV fallback for direct camera control.

2. **Smart Book & Document Scanning Modes**:
   - **Single Flat Page Mode**: Automatic boundary detection, cropping, and background purification.
   - **Facing Pages (Book Mode)**: Automatically flattens curved book pages and splits double-facing spreads into individual Left and Right pages.
   - **Hands-Free Auto Page-Turn Detection**: Automatically triggers a scan when you flip the book page.
   - **Periodic Interval Scanning**: Continuous hands-free scanning at configurable intervals (e.g. every 3–10 seconds).
   - **One-Key Capture**: Spacebar shortcut for instant, latency-free document scanning.

3. **CZUR AI Image Enhancement & Dewarping**:
   - **Book Curve Flattening**: Straightens curved text lines from thick bound books.
   - **Finger / Thumb Cot Removal**: Intelligently erases yellow silicone finger cots and fingers from the page margins.
   - **Auto Deskew & Alignment**: Corrects page skew and rotation angles automatically.
   - **Multi-Filter Color Modes**:
     - *Color Enhanced*: Vibrant colors with shadow and glare reduction.
     - *Original Colors*: Unaltered true camera capture.
     - *Document B&W*: Crisp binarization for clean printed text.
     - *Grayscale*: 8-bit normalized grayscale.
     - *Stamp Preservation*: Converts black text to pure B&W while preserving red and blue official seals/stamps.

4. **OCR & Multi-Format Document Export**:
   - **Searchable PDF**: Exports multi-page PDFs with embedded invisible OCR text layers.
   - **Microsoft Word (.docx)**: Generates formatted Word documents with embedded images and editable text.
   - **Plain Text (.txt) & Images (.jpg, .png, .tiff)**: Batch export with configurable quality.
   - **Built-in OCR Text Inspector**: Side-by-side viewer with live search and clipboard copy.

5. **Developer & Diagnostics Console**:
   - Interactive JSON-RPC terminal to test any SDK method (`system.ping`, `system.info`, `system.capabilities`, `device.list`, `auth.create_session`, `twain.status`, etc.) in real time.

---

## 🚀 Getting Started

### 1. Requirements & Prerequisites
Ensure Python 3.10+ is installed with the required libraries:
```bash
pip install -r requirements.txt
```

### 2. Launch the Application
Simply run:
```bash
python main.py
```

---

## 📂 Architecture Overview

```
s:/osmtest/
├── czur_app/
│   ├── __init__.py
│   ├── czur_sdk_client.py       # JSON-RPC (17090) & Video WS (17091) client
│   ├── czur_dll_bridge.py       # Ctypes wrapper for native CZUR DLLs
│   ├── czur_image_processor.py  # Dewarping, finger erase, color filters, split
│   ├── czur_ocr_engine.py       # OCR recognition and text extraction
│   ├── document_manager.py      # Project pages & multi-format export (PDF, DOCX)
│   ├── theme.py                 # Modern dark mode QSS stylesheets
│   └── ui/
│       ├── __init__.py
│       ├── main_window.py       # Main Application Window
│       ├── camera_view.py       # Live camera preview with grid & overlays
│       ├── gallery_view.py      # Filmstrip thumbnails & page editor
│       ├── ocr_view.py          # OCR text extractor & search
│       ├── settings_dialog.py   # SDK daemon & connection settings
│       └── rpc_console.py       # Developer JSON-RPC terminal
├── main.py                      # Main entry point
└── requirements.txt             # Dependency specifications
```

---

## 🔧 SDK Communication Ports

| Service | Port | Protocol | Description |
|---|---|---|---|
| **Command Lane** | `17090` | `ws://` (JSON-RPC 2.0) | Heartbeat, device control, auth, capture triggers |
| **Video Stream** | `17091` | `ws://` (Binary MJPEG) | Real-time video frame and detected bounding rects |
| **Demo Web Site** | `17081` | `http://` | CZUR Web Demo interface |
| **Admin Console** | `17080` | `http://` | Runtime status & health |
