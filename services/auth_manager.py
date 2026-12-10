"""
Authentication & Session Authorization Manager for OSM Scanner Studio
Maintains current user session, role verification, and granular permission checks.
"""

import logging
import time
from typing import Dict, Any, List, Optional, Callable, Set

from database.connection import get_db_connection

logger = logging.getLogger("OSM_AuthManager")


class AuthManager:
    _instance: Optional["AuthManager"] = None

    def __init__(self):
        self._current_user: Optional[Dict[str, Any]] = None
        self._listeners: List[Callable[[Optional[Dict[str, Any]]], None]] = []
        self._failed_attempts: Dict[str, List[float]] = {}
        self._lockout_window: float = 60.0
        self._max_failed_attempts: int = 5

    @classmethod
    def get_instance(cls) -> "AuthManager":
        if cls._instance is None:
            cls._instance = AuthManager()
        return cls._instance

    @property
    def current_user(self) -> Optional[Dict[str, Any]]:
        return self._current_user

    @property
    def is_authenticated(self) -> bool:
        return self._current_user is not None

    def add_listener(self, callback: Callable[[Optional[Dict[str, Any]]], None]):
        if callback not in self._listeners:
            self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[Optional[Dict[str, Any]]], None]):
        if callback in self._listeners:
            self._listeners.remove(callback)

    def _notify_listeners(self):
        for cb in self._listeners:
            try:
                cb(self._current_user)
            except Exception as e:
                logger.error(f"Error in auth listener: {e}")

    def login(self, email_or_username: str, password: str) -> tuple[bool, str, Optional[Dict[str, Any]]]:
        """
        Authenticates user against DatabaseManager with rate limiting and sanitized error reporting (H10).
        Returns (success, message, user_dict).
        """
        if not email_or_username or not password:
            return False, "Please enter both Email/Username and Password.", None

        clean_key = email_or_username.strip().lower()
        now = time.time()
        # Prune older attempts and check lockout threshold
        attempts = [t for t in self._failed_attempts.get(clean_key, []) if now - t < self._lockout_window]
        self._failed_attempts[clean_key] = attempts
        if len(attempts) >= self._max_failed_attempts:
            remaining = int(self._lockout_window - (now - attempts[0]))
            return False, f"Too many failed login attempts. Account temporarily locked for {max(remaining, 1)}s.", None

        try:
            db = get_db_connection()
            user = db.authenticate_user(email_or_username, password)
            if not user:
                self._failed_attempts[clean_key].append(now)
                return False, "Invalid username or password. Please check your credentials.", None

            if not user.get("IsActive", True):
                return False, "Account is disabled. Please contact your administrator.", None

            # Reset failed attempts counter on successful login
            self._failed_attempts.pop(clean_key, None)
            self._current_user = user
            logger.info(f"User '{user.get('Name')}' ({user.get('RoleName')}) logged in successfully.")
            self._notify_listeners()
            return True, "Login successful.", user
        except Exception as e:
            self._failed_attempts[clean_key].append(now)
            logger.error(f"Login authentication internal exception: {e}")
            try:
                from database.db_config import is_db_configured
                if not is_db_configured():
                    return False, "Database is not configured. Click 'Database Settings...' below to set up MySQL.", None
            except Exception:
                pass
            # Sanitize error output to prevent leaking database exception text to UI
            return False, "Authentication service error. Please verify database connectivity in Database Settings.", None

    def auto_login_default(self) -> Optional[Dict[str, Any]]:
        """
        Automatically establishes default administrator session on application start,
        enabling instant UI launch without blocking the operator with a modal prompt.
        """
        try:
            import json
            db = get_db_connection()
            users = db.get_users()
            admin_user = next((u for u in users if str(u.get("RoleName", "")).lower() == "admin"), None)
            if not admin_user and users:
                admin_user = users[0]
            if admin_user:
                user_id = admin_user.get("Id")
                user_data = db.get_user_by_id(user_id) if user_id else admin_user
                user_type = str(user_data.get("UserType", "admin")).strip()
                role = db.get_role_by_name(user_type)
                if not role:
                    role = db.get_role_by_id(user_data.get("RoleId", 1))

                permissions = []
                role_name = "Admin"
                hierarchy_level = 1
                if role:
                    role_name = role.get("RoleName", "Admin")
                    hierarchy_level = role.get("HierarchyLevel", 1)
                    perms_raw = role.get("Permissions")
                    if isinstance(perms_raw, list):
                        permissions = perms_raw
                    elif isinstance(perms_raw, str) and perms_raw:
                        try:
                            permissions = json.loads(perms_raw)
                        except Exception:
                            permissions = [p.strip() for p in perms_raw.split(",") if p.strip()]

                self._current_user = {
                    "Id": user_id,
                    "Name": user_data.get("Name", "System Administrator"),
                    "Email": user_data.get("Email", "admin@osm.com"),
                    "UserType": user_type,
                    "RoleName": role_name,
                    "RoleId": role.get("RoleId") if role else 1,
                    "HierarchyLevel": hierarchy_level,
                    "Permissions": permissions,
                    "Phone": user_data.get("Phone", ""),
                    "Address": user_data.get("Address", ""),
                    "IsActive": bool(user_data.get("IsActive", 1))
                }
                logger.info(f"Auto-authenticated as '{self._current_user.get('Name')}' ({self._current_user.get('RoleName')}).")
                self._notify_listeners()
                return self._current_user
        except Exception as e:
            logger.warning(f"Auto-login error: {e}")
        return None

    def logout(self):
        """Clears current active user session."""
        if self._current_user:
            logger.info(f"User '{self._current_user.get('Name')}' logged out.")
        self._current_user = None
        self._notify_listeners()

    def refresh_session(self):
        """Reloads current active user profile and permissions directly from backend database."""
        if not self._current_user:
            return
        user_id = self._current_user.get("Id")
        if user_id:
            try:
                import json
                db = get_db_connection()
                user_data = db.get_user_by_id(user_id)
                if user_data:
                    user_type = str(user_data.get("UserType", "operator")).strip()
                    role = db.get_role_by_name(user_type)
                    if not role:
                        role = db.get_role_by_id(user_data.get("RoleId", 4))
                    
                    permissions = []
                    role_name = user_type.capitalize()
                    hierarchy_level = 4
                    if role:
                        role_name = role.get("RoleName", role_name)
                        hierarchy_level = role.get("HierarchyLevel", 4)
                        perms_raw = role.get("Permissions")
                        if isinstance(perms_raw, list):
                            permissions = perms_raw
                        elif isinstance(perms_raw, str) and perms_raw:
                            try:
                                permissions = json.loads(perms_raw)
                            except Exception:
                                permissions = [p.strip() for p in perms_raw.split(",") if p.strip()]

                    self._current_user.update({
                        "Name": user_data.get("Name"),
                        "Email": user_data.get("Email"),
                        "UserType": user_type,
                        "RoleName": role_name,
                        "RoleId": role.get("RoleId") if role else None,
                        "HierarchyLevel": hierarchy_level,
                        "Permissions": permissions,
                        "Phone": user_data.get("Phone", ""),
                        "Address": user_data.get("Address", ""),
                        "IsActive": bool(user_data.get("IsActive", 1))
                    })
                    self._notify_listeners()
            except Exception as e:
                logger.warning(f"Error refreshing session: {e}")

    def set_user_directly(self, user_dict: Dict[str, Any]):
        """Explicitly sets active session (e.g. for testing or auto-login)."""
        self._current_user = user_dict
        self._notify_listeners()


    # -------------------------------------------------------------
    # Permission Checks
    # -------------------------------------------------------------
    def get_permissions(self) -> Set[str]:
        if not self._current_user:
            return set()
        perms = self._current_user.get("Permissions", [])
        norm = set(p.upper() for p in perms)
        if "MANAGE_BARCODES" in norm or "MANAGE_UNIQUE_CODES" in norm:
            norm.update({"MANAGE_BARCODES", "MANAGE_UNIQUE_CODES"})
        return norm

    def has_permission(self, permission: str) -> bool:
        """
        Checks if current user has the specific permission dynamically from DB.
        """
        if not self._current_user:
            return False
        user_perms = self.get_permissions()
        return permission.strip().upper() in user_perms

    def has_any_permission(self, *permissions: str) -> bool:
        if not self._current_user:
            return False
        user_perms = self.get_permissions()
        return any(p.strip().upper() in user_perms for p in permissions)

    def has_all_permissions(self, *permissions: str) -> bool:
        if not self._current_user:
            return False
        user_perms = self.get_permissions()
        return all(p.strip().upper() in user_perms for p in permissions)


    def is_admin(self) -> bool:
        if not self._current_user:
            return False
        role = str(self._current_user.get("RoleName", "")).strip().lower()
        ut = str(self._current_user.get("UserType", "")).strip().lower()
        admin_roles = {"admin", "administrator", "system administrator"}
        return role in admin_roles or ut in admin_roles

    def is_operator(self) -> bool:
        if not self._current_user:
            return False
        role = str(self._current_user.get("RoleName", "")).strip().lower()
        ut = str(self._current_user.get("UserType", "")).strip().lower()
        op_roles = {"operator", "scanner operator"}
        return role in op_roles or ut in op_roles

    def is_coordinator(self) -> bool:
        if not self._current_user:
            return False
        role = str(self._current_user.get("RoleName", "")).strip().lower()
        ut = str(self._current_user.get("UserType", "")).strip().lower()
        coord_roles = {"coordinator", "exam coordinator"}
        return role in coord_roles or ut in coord_roles

    def get_display_name(self) -> str:
        if not self._current_user:
            return "Guest"
        return self._current_user.get("Name") or self._current_user.get("Email") or "User"

    def get_role_name(self) -> str:
        if not self._current_user:
            return "Guest"
        return self._current_user.get("RoleName") or self._current_user.get("UserType") or "Operator"

    def get_role_badge(self) -> str:
        if not self._current_user:
            return "Guest"
        return self._current_user.get("RoleName", "User")


auth_manager = AuthManager.get_instance()

