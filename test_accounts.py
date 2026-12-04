import tempfile
import unittest
from pathlib import Path

from accounts import Accounts


class AccountTests(unittest.TestCase):
    def test_account_and_session_lifecycle(self):
        with tempfile.TemporaryDirectory() as folder:
            accounts = Accounts(Path(folder))
            accounts.add("admin", "temporary-password", admin=True)
            accounts.add("member", "another-temporary-password")
            self.assertIsNone(accounts.authenticate("admin", "wrong-password"))
            old = accounts.authenticate("admin", "temporary-password")
            self.assertEqual(accounts.session(old)["role"], "admin")
            self.assertTrue(accounts.session(old)["temporary"])
            new = accounts.change_password("admin", "temporary-password", "changed-admin-password")
            self.assertIsNone(accounts.session(old))
            self.assertFalse(accounts.session(new)["temporary"])
            member = accounts.authenticate("member", "another-temporary-password")
            self.assertEqual(accounts.session(member)["role"], "member")
            accounts.remove_member("member")
            self.assertIsNone(accounts.session(member))
            accounts.logout(new)
            self.assertIsNone(accounts.session(new))
