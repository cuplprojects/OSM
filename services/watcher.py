"""
OSM Scanner Hot-Folder & Batch Watcher Service
Monitors incoming scan directories, validates completed booklet folders,
generates stamped PDFs, logs to database, and quarantines invalid folders to Exceptions.
"""

import logging
import os
import shutil
import time
import threading
from typing import Dict, Any, Optional, Callable, Union, Set

from .file_loader import FileLoader
from utils.pdf_generator import PDFGenerator

logger = logging.getLogger("OSM_HotFolder_Watcher")


class HotFolderWatcher:
    """
    Background file-system watcher for automated physical scanner integration.
    """
    def __init__(
        self,
        input_folder: str,
        output_folder: str,
        exceptions_folder: Optional[str] = None,
        project_name: str = "DEFAULT_PROJECT",
        template_config: Optional[Dict[str, Any]] = None,
        barcode_prefix: str = "EXAM2026",
        poll_interval: float = 2.0,
        debounce_seconds: float = 3.0,
        on_processed_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        project_id: Optional[Union[str, int]] = None,
        paper_id: Optional[Union[str, int]] = None
    ):
        self.input_folder = input_folder
        self.output_folder = output_folder
        self.exceptions_folder = exceptions_folder or os.path.join(output_folder, "Exceptions")
        self.project_name = project_name
        self.template_config = template_config or {}
        self.barcode_prefix = barcode_prefix
        self.poll_interval = poll_interval
        self.debounce_seconds = debounce_seconds
        self.on_processed_callback = on_processed_callback
        self.project_id = project_id
        self.paper_id = paper_id

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._folder_snapshots: Dict[str, Dict[str, Any]] = {}
        self._processed_folders = set()

        os.makedirs(self.input_folder, exist_ok=True)
        os.makedirs(self.output_folder, exist_ok=True)
        os.makedirs(self.exceptions_folder, exist_ok=True)

    def start(self):
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._watch_loop, daemon=True, name="OSM_HotFolder_Watcher")
        self._thread.start()
        logger.info(f"HotFolder Watcher started monitoring: {self.input_folder}")

    def is_alive(self) -> bool:
        return self._running and self._thread is not None and self._thread.is_alive()

    @property
    def is_running(self) -> bool:
        return self.is_alive()

    def stop(self):
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        logger.info("HotFolder Watcher stopped.")

    def _watch_loop(self):
        while self._running:
            try:
                self._check_hot_folder()
            except Exception as e:
                logger.error(f"Error in watcher check: {e}")
            time.sleep(self.poll_interval)

    def _check_hot_folder(self):
        # Prune in-memory state of folders that no longer exist on disk
        dead_folders = [f for f in self._processed_folders if not os.path.exists(f)]
        for df in dead_folders:
            self._processed_folders.remove(df)
            self._folder_snapshots.pop(df, None)

        booklets = FileLoader.scan_batch_directory(self.input_folder)
        current_time = time.time()

        for b in booklets:
            folder_path = b["folder_path"]
            if folder_path in self._processed_folders:
                continue

            img_count = b["page_count"]
            expected_total = int(self.template_config.get("total_pages", 0))

            # Track folder state for debouncing
            if folder_path not in self._folder_snapshots:
                self._folder_snapshots[folder_path] = {
                    "last_count": img_count,
                    "last_change_time": current_time
                }
                continue

            prev_state = self._folder_snapshots[folder_path]
            if img_count != prev_state["last_count"]:
                prev_state["last_count"] = img_count
                prev_state["last_change_time"] = current_time
                continue

            # Ready condition: count matches expected_total OR quiet debounce time exceeded
            is_ready = False
            if expected_total > 0 and img_count >= expected_total:
                is_ready = True
            elif (current_time - prev_state["last_change_time"]) >= self.debounce_seconds and img_count > 0:
                is_ready = True

            if is_ready:
                self._process_booklet(folder_path, b["booklet_name"])

    def _process_booklet(self, folder_path: str, booklet_name: str):
        logger.info(f"Processing detected booklet folder: {folder_path}")

        try:
            success, msg, val_rep, pdf_rep = PDFGenerator.generate_pdf_per_folder_with_page_validation(
                input_folder=folder_path,
                output_folder=self.output_folder,
                project_name=self.project_name,
                barcode_prefix=self.barcode_prefix,
                template_config=self.template_config,
                validate_page_numbers=True,
                project_id=self.project_id,
                paper_id=self.paper_id
            )
        except Exception as proc_ex:
            logger.error(f"Unexpected error compiling booklet {booklet_name}: {proc_ex}")
            # Do NOT mark processed on failure so scanner watcher can retry safely (H6)
            return

        result_event = {
            "booklet_name": booklet_name,
            "folder_path": folder_path,
            "success": success,
            "message": msg,
            "validation_report": val_rep,
            "pdf_report": pdf_rep
        }

        if success:
            # Mark processed ONLY after full PDF generation and DB recording succeeds (H6)
            self._processed_folders.add(folder_path)
        else:
            logger.warning(f"Booklet {booklet_name} failed validation. Moving to exceptions...")
            target_exc = os.path.join(self.exceptions_folder, booklet_name)
            # Preserve existing exception folders by appending timestamp rather than deleting (H9)
            if os.path.exists(target_exc):
                target_exc = os.path.join(self.exceptions_folder, f"{booklet_name}_{int(time.time())}")
            try:
                shutil.move(folder_path, target_exc)
                result_event["exception_path"] = target_exc
                self._processed_folders.add(folder_path)
            except Exception as e:
                logger.error(f"Failed to move to exception folder: {e}")

        if self.on_processed_callback:
            try:
                self.on_processed_callback(result_event)
            except Exception as e:
                logger.error(f"Callback error: {e}")
