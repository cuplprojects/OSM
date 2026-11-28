import unittest
import sys
import os

from PyQt6.QtWidgets import QApplication, QWidget

# Ensure application path is in sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.auth_manager import auth_manager
from czur_app.ui.osm_scanner_view import OSMScannerView

class TestRolePermissionSwitch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not QApplication.instance():
            cls.app = QApplication(sys.argv)
        else:
            cls.app = QApplication.instance()

    def setUp(self):
        # Set up an admin session
        self.admin_user = {
            "Id": 1,
            "Name": "System Administrator",
            "Email": "admin@osm.com",
            "UserType": "admin",
            "RoleName": "Admin",
            "RoleId": 1,
            "HierarchyLevel": 1,
            "Permissions": ["ALL_PERMISSIONS", "MANAGE_SETTINGS", "READ_ROLE", "CREATE_USER"],
            "IsActive": True
        }
        self.operator_user = {
            "Id": 2,
            "Name": "Test Operator",
            "Email": "operator@osm.com",
            "UserType": "operator",
            "RoleName": "Operator",
            "RoleId": 4,
            "HierarchyLevel": 4,
            "Permissions": ["SCANNER_CONTROL", "SCAN_PREVIEW", "CREATE_SCRIPT"],
            "IsActive": True
        }
        auth_manager.set_user_directly(self.admin_user)
        self.view = OSMScannerView()

    def tearDown(self):
        auth_manager.logout()
        self.view.deleteLater()

    def test_admin_has_permission_for_roles_and_settings(self):
        auth_manager.set_user_directly(self.admin_user)
        self.assertTrue(auth_manager.is_admin())
        
        # Admin can access roles view
        if hasattr(self.view, "tab_roles") and self.view.tab_roles:
            self.assertTrue(self.view.is_page_permitted(self.view.tab_roles))
        self.assertTrue(self.view.is_page_permitted("tab_roles"))
        self.assertTrue(self.view.is_page_permitted(self.view.tab_config))
        dummy_cam = QWidget()
        self.view.register_studio_pages(camera_widget=dummy_cam)
        self.assertTrue(self.view.is_page_permitted(self.view.tab_camera))

    def test_operator_blocked_from_roles_and_redirected(self):
        # Start as Admin on Roles & Permissions tab
        auth_manager.set_user_directly(self.admin_user)
        self.view._open_roles_dialog()
        roles_widget = getattr(self.view, "tab_roles", None)
        self.assertIsNotNone(roles_widget)
        self.assertEqual(self.view.stack_pages.currentWidget(), roles_widget)

        # Switch user to Operator (who lacks READ_ROLE / admin privileges)
        auth_manager.set_user_directly(self.operator_user)
        self.assertFalse(auth_manager.is_admin())
        self.assertFalse(self.view.is_page_permitted(roles_widget))

        # Even if window/view is hidden (simulating logout/login while window is hidden)
        self.view.hide()
        self.view.apply_permissions()

        # The current active page must NOT be roles_widget
        current_after = self.view.stack_pages.currentWidget()
        self.assertNotEqual(current_after, roles_widget, "Operator must never remain on Roles & Permissions view!")
        self.assertTrue(self.view.is_page_permitted(current_after), "Current page must be permitted for Operator")

    def test_direct_switch_to_roles_blocked_for_operator(self):
        auth_manager.set_user_directly(self.operator_user)
        roles_widget = getattr(self.view, "tab_roles", None)
        if not roles_widget:
            from czur_app.ui.roles_permissions_dialog import RolesPermissionsWidget
            roles_widget = RolesPermissionsWidget(parent=self.view)
            self.view.register_system_pages(roles_widget=roles_widget)

        # Attempt to explicitly switch to roles view
        self.view.switch_to_page(roles_widget)

        # Stack must reject roles_widget and switch to permitted page
        current = self.view.stack_pages.currentWidget()
        self.assertNotEqual(current, roles_widget)
        self.assertTrue(self.view.is_page_permitted(current))

if __name__ == "__main__":
    unittest.main()
