"""
Table Service for OSM Application.
Mirrors the web version's tableService.js (useTable hook) with full support for:
- Pagination (current page, total pages, page size, start/end counters)
- Sorting (column sorting ascending/descending with natural/numeric/string support)
- Searching (case-insensitive multi-field search)
- Filtering (multi-criteria key-value filters)
- Reactive Qt signal updates for real-time table re-rendering
"""

import math
import re
from typing import Dict, Any, List, Optional, Callable, Union
from PyQt6.QtCore import QObject, pyqtSignal


def _natural_sort_key(value: Any) -> tuple:
    """Helper to cleanly sort values that may be None, integers, floats, or alphanumeric strings."""
    if value is None:
        return (0, 0, "")
    if isinstance(value, (int, float)):
        return (1, float(value), "")
    
    val_str = str(value).strip()
    # Try parsing pure numeric
    try:
        return (1, float(val_str), "")
    except ValueError:
        pass
    
    # Natural sort for alphanumeric strings like "Page 2" vs "Page 10"
    parts = re.split(r'(\d+)', val_str.lower())
    processed = []
    for part in parts:
        if part.isdigit():
            processed.append(int(part))
        else:
            processed.append(part)
    return (2, 0, processed)


class TableService(QObject):
    """
    Centralized Table Service managing pagination, searching, sorting, and filtering state.
    Matches the exact state and behavior of the Web OSM Portal's useTable hook.
    """
    # Signals
    data_changed = pyqtSignal()
    loading_changed = pyqtSignal(bool)
    page_changed = pyqtSignal(int)

    def __init__(
        self,
        fetch_fn: Optional[Callable[[Dict[str, Any]], Union[List[Dict[str, Any]], Dict[str, Any]]]] = None,
        page_size: int = 10,
        page_size_options: Optional[List[int]] = None,
        parent: Optional[QObject] = None
    ):
        super().__init__(parent)
        self._fetch_fn = fetch_fn
        self._all_items: List[Dict[str, Any]] = []
        self._filtered_items: List[Dict[str, Any]] = []
        self._current_page_items: List[Dict[str, Any]] = []

        self._page: int = 1
        self._page_size: int = page_size if page_size > 0 else 10
        self._page_size_options: List[int] = page_size_options or [5, 10, 25, 50, 100]

        self._search: str = ""
        self._sort_field: str = ""
        self._sort_order: str = "asc"  # "asc" or "desc"
        self._filters: Dict[str, Any] = {}
        self._loading: bool = False
        self._column_mappings: Dict[int, str] = {}  # col_index -> field_key
        self._filter_options: Dict[str, List[tuple]] = {}  # field_key -> [(label, value), ...]
        self._backend_total_count: Optional[int] = None

    # -------------------------------------------------------------------------
    # Properties
    # -------------------------------------------------------------------------
    @property
    def items(self) -> List[Dict[str, Any]]:
        """Returns the slice of items for the currently active page."""
        return self._current_page_items

    @property
    def all_items(self) -> List[Dict[str, Any]]:
        """Returns all un-sliced items currently loaded in memory."""
        return self._all_items

    @property
    def total_count(self) -> int:
        """Total number of items matching current search and filter criteria."""
        if self._fetch_fn is not None and self._backend_total_count is not None:
            return self._backend_total_count
        return len(self._filtered_items)

    @property
    def total_pages(self) -> int:
        """Total number of pages based on total_count and page_size."""
        if self.total_count == 0:
            return 1
        return max(1, math.ceil(self.total_count / self._page_size))

    @property
    def page(self) -> int:
        """1-based current page index."""
        return self._page

    @property
    def page_size(self) -> int:
        return self._page_size

    @property
    def page_size_options(self) -> List[int]:
        return list(self._page_size_options)

    @property
    def search(self) -> str:
        return self._search

    @property
    def sort_field(self) -> str:
        return self._sort_field

    @property
    def sort_order(self) -> str:
        return self._sort_order

    @property
    def filters(self) -> Dict[str, Any]:
        return dict(self._filters)

    @property
    def loading(self) -> bool:
        return self._loading

    @property
    def start_item(self) -> int:
        """1-based start item index for 'Showing X–Y of Z'."""
        if self.total_count == 0:
            return 0
        return (self._page - 1) * self._page_size + 1

    @property
    def end_item(self) -> int:
        """1-based end item index for 'Showing X–Y of Z'."""
        return min(self._page * self._page_size, self.total_count)

    # -------------------------------------------------------------------------
    # Core Methods
    # -------------------------------------------------------------------------
    def set_data(self, data: List[Dict[str, Any]], reset_page: bool = True):
        """Sets raw in-memory item list and recomputes filtering, sorting, and pagination."""
        self._all_items = list(data or [])
        if reset_page:
            self._page = 1
        self._recompute()

    def set_items(self, items: List[Dict[str, Any]], reset_page: bool = True):
        """Convenience alias for set_data."""
        self.set_data(items, reset_page)

    def set_fetch_fn(self, fetch_fn: Callable[[Dict[str, Any]], Any]):
        """Sets a dynamic data fetch function for server-side or database-driven pagination."""
        self._fetch_fn = fetch_fn
        self.refresh()

    def set_column_mappings(self, mappings: Dict[int, str]):
        """Associates QTableWidget column indices with dictionary field names for sorting."""
        self._column_mappings = dict(mappings)

    def set_filter_options(self, options_map: Dict[str, List[tuple]]):
        """Registers explicit (label, value) dropdown choices for specific filterable columns."""
        self._filter_options = {k: list(v) for k, v in (options_map or {}).items()}

    def get_filter_options(self, field: str) -> Optional[List[tuple]]:
        """Returns configured dropdown options for a column field, if any."""
        return self._filter_options.get(field)

    def get_field_for_column(self, col: int) -> Optional[str]:
        return self._column_mappings.get(col)

    def set_page(self, page: int):
        """Changes the current page with boundary clamping."""
        clamped_page = max(1, min(page, self.total_pages))
        if clamped_page != self._page or (self._fetch_fn and not self._current_page_items):
            self._page = clamped_page
            if self._fetch_fn:
                self._fetch_remote()
            else:
                self._slice_page()
                self.page_changed.emit(self._page)
                self.data_changed.emit()

    def set_page_size(self, size: int):
        """Updates the page size and resets to page 1."""
        if size > 0 and size != self._page_size:
            self._page_size = size
            self._page = 1
            if self._fetch_fn:
                self._fetch_remote()
            else:
                self._recompute()

    def set_search(self, query: str):
        """Sets the search query, resets to page 1, and filters data."""
        clean_query = query.strip()
        if clean_query != self._search:
            self._search = clean_query
            self._page = 1
            if self._fetch_fn:
                self._fetch_remote()
            else:
                self._recompute()

    def set_filter(self, key: str, value: Any):
        """Sets a specific filter key and refreshes data."""
        if value is None or value == "" or str(value).lower() in ("all", "none"):
            self._filters.pop(key, None)
        else:
            self._filters[key] = value
        self._page = 1
        if self._fetch_fn:
            self._fetch_remote()
        else:
            self._recompute()

    def set_filters(self, filters: Dict[str, Any]):
        """Replaces all active filters."""
        self._filters = {
            k: v for k, v in filters.items()
            if v is not None and v != "" and str(v).lower() not in ("all", "none")
        }
        self._page = 1
        if self._fetch_fn:
            self._fetch_remote()
        else:
            self._recompute()

    def remove_filter(self, key: str):
        """Removes a specific filter key and refreshes data."""
        self.set_filter(key, "")

    def clear_filters(self):
        """Clears all active filters and resets to page 1."""
        self._filters.clear()
        self._page = 1
        if self._fetch_fn:
            self._fetch_remote()
        else:
            self._recompute()

    def handle_sort(self, field: str):
        """
        Toggles sort direction on the same field or switches to new field ascending.
        Matches web handleSort behavior.
        """
        if not field:
            return
        if self._sort_field == field:
            self._sort_order = "desc" if self._sort_order == "asc" else "asc"
        else:
            self._sort_field = field
            self._sort_order = "asc"
        if self._fetch_fn:
            self._fetch_remote()
        else:
            self._recompute()

    def handle_column_header_clicked(self, col_index: int):
        """Handles a click on a QTableWidget horizontal header column."""
        field = self._column_mappings.get(col_index)
        if field:
            self.handle_sort(field)

    def refresh(self):
        """Forces re-computation or re-fetching of data."""
        if self._fetch_fn:
            self._fetch_remote()
        else:
            self._recompute()

    # -------------------------------------------------------------------------
    # Internal Pipeline: Filter -> Search -> Sort -> Slice
    # -------------------------------------------------------------------------
    def _fetch_remote(self):
        """Executes the fetch function if dynamic querying is configured."""
        if not self._fetch_fn:
            return
        self._loading = True
        self.loading_changed.emit(True)
        try:
            params = {
                "page": self._page,
                "pageSize": self._page_size,
                "search": self._search,
                "sortField": self._sort_field,
                "sortOrder": self._sort_order,
                "filters": dict(self._filters),
                **self._filters
            }
            res = self._fetch_fn(params)
            if isinstance(res, dict) and "items" in res:
                self._current_page_items = list(res.get("items", []))
                self._backend_total_count = int(res.get("total_count", res.get("totalCount", len(self._current_page_items))))
                self._filtered_items = self._current_page_items
                self._all_items = self._current_page_items
            elif isinstance(res, list):
                self._backend_total_count = None
                self._all_items = list(res)
                self._recompute()
        except Exception as e:
            pass
        finally:
            self._loading = False
            self.loading_changed.emit(False)
            self.page_changed.emit(self._page)
            self.data_changed.emit()

    def _recompute(self):
        """Executes client-side Filter -> Search -> Sort -> Page Slicing."""
        # 1. Filters
        filtered = []
        for item in self._all_items:
            matches_filter = True
            for f_key, f_val in self._filters.items():
                item_val = item.get(f_key)
                if isinstance(f_val, bool):
                    if bool(item_val) != f_val:
                        matches_filter = False
                        break
                elif str(f_val).strip().lower() in ("active", "enabled"):
                    if item_val not in (1, True, "1", "True", "true", "Active", "active"):
                        matches_filter = False
                        break
                elif str(f_val).strip().lower() in ("inactive", "disabled"):
                    if item_val not in (0, False, "0", "False", "false", "Inactive", "inactive"):
                        matches_filter = False
                        break
                elif str(f_val).lower() not in str(item_val if item_val is not None else "").lower():
                    matches_filter = False
                    break
            if matches_filter:
                filtered.append(item)

        # 2. Search
        if self._search:
            s_lower = self._search.lower()
            searched = []
            for item in filtered:
                matched_search = False
                for val in item.values():
                    if val is not None and s_lower in str(val).lower():
                        matched_search = True
                        break
                if matched_search:
                    searched.append(item)
            filtered = searched

        # 3. Sort
        if self._sort_field:
            reverse = (self._sort_order == "desc")
            try:
                filtered.sort(
                    key=lambda it: _natural_sort_key(it.get(self._sort_field)),
                    reverse=reverse
                )
            except Exception:
                pass

        self._filtered_items = filtered

        # 4. Clamp current page
        max_pages = self.total_pages
        if self._page > max_pages:
            self._page = max_pages
        if self._page < 1:
            self._page = 1

        # 5. Slice page
        self._slice_page()
        self.data_changed.emit()

    def _slice_page(self):
        """Slices the filtered items for the current page window."""
        start_idx = (self._page - 1) * self._page_size
        end_idx = start_idx + self._page_size
        self._current_page_items = self._filtered_items[start_idx:end_idx]
