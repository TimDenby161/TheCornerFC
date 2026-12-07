"""The emails' shared design (thecornerfc/pipeline/email_layout.py): values are escaped, nothing is
fetched, and the sign-up and reset templates in site/email-templates/ are the ones it makes."""
import unittest
from pathlib import Path

from thecornerfc.pipeline import email_layout as layout

ROOT = Path(__file__).resolve().parents[1]


class LayoutTest(unittest.TestCase):
    def test_values_are_escaped_and_nothing_is_fetched(self):
        html = layout.page(title="t", preheader="p", headline="<script>", blocks=[layout.paragraph("<b>x</b>")],
                           footer=["f"], unsubscribe="https://thecornerfc.com/email/unsubscribe?t=1&k=results")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", html)
        self.assertIn('href="https://thecornerfc.com/email/unsubscribe?t=1&amp;k=results"', html)
        for fetched in ("<img", "<link", "<script", "url("):
            self.assertNotIn(fetched, html)

    def test_an_account_email_has_no_unsubscribe(self):
        self.assertNotIn("Unsubscribe", layout.page(title="t", preheader="p", headline="h", blocks=[], footer=[]))

    def test_the_auth_templates_on_disk_are_the_ones_made_here(self):
        for name in layout.AUTH:
            self.assertEqual((ROOT / f"site/email-templates/{name}.html").read_text(), layout.auth_template(name), name)

    def test_the_auth_links_work_in_any_browser(self):
        # guide/accounts.md: token_hash links, not Supabase's default {{ .ConfirmationURL }}
        self.assertIn("token_hash={{ .TokenHash }}&amp;type=email", layout.auth_template("confirm-signup"))
        self.assertIn("token_hash={{ .TokenHash }}&amp;type=recovery", layout.auth_template("reset-password"))


if __name__ == "__main__":
    unittest.main()
