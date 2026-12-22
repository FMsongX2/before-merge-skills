import unittest

from support import check, invalid


def urlset(*locations):
    entries = "".join(f"<url><loc>{loc}</loc></url>" for loc in locations)
    return f"<urlset>{entries}</urlset>"


class SitemapDiffTests(unittest.TestCase):
    def test_single_moves(self):
        before = urlset("https://example.org/catalog")
        for target, code in [("http://example.org/catalog", "scheme-changed"),
                             ("https://shop.example.org/catalog", "host-changed"),
                             ("https://example.org:8443/catalog", "host-changed"),
                             ("https://example.org/catalog/", "slash-changed")]:
            with self.subTest(target=target):
                findings = check("sitemap-diff", before, urlset(target))
                self.assertEqual([f["code"] for f in findings], [code])

    def test_redaction_on_both_sides_and_paired_move(self):
        before = urlset("https://hidden@example.org/old?private#anchor",
                        "https://example.org/move?private")
        after = urlset("https://hidden@example.org/new?private#anchor",
                       "https://hidden@docs.example.org/move#anchor")
        findings = check("sitemap-diff", before, after)
        self.assertCountEqual([f["code"] for f in findings], ["route-removed", "route-added", "host-changed"])
        for value in ("hidden", "private", "anchor"):
            self.assertNotIn(value, str(findings))

    def test_equivalent_inventory_and_ignored_components(self):
        before = urlset("https://EXAMPLE.org:443", "https://example.org/", "https://example.org/x?q=1&amp;y=2")
        after = urlset("https://reader@example.org/x#section", "https://example.org/")
        self.assertEqual(check("sitemap-diff", before, after), [])

    def test_ambiguous_hosts_do_not_invent_a_move(self):
        before = urlset("https://one.example.org/a", "https://two.example.org/a")
        after = urlset("https://example.org/a")
        findings = check("sitemap-diff", before, after)
        self.assertCountEqual([f["code"] for f in findings], ["route-removed", "route-removed", "route-added"])

    def test_unsupported_and_malformed_documents(self):
        good = urlset("https://example.org/")
        for data in ("<!DOCTYPE urlset>" + good,
                     '<!DOCTYPE urlset [<!ENTITY page "https://example.org/">]>' + urlset("&page;"),
                     "<sitemapindex/>", "<urlset>", "<urlset><url/></urlset>",
                     "<urlset><url><loc>https://example.org/</loc><loc/></url></urlset>",
                     urlset("/local"), urlset("https://example.org:70000/path"),
                     urlset("https://example.org/bad%"), urlset("file:///local")):
            with self.subTest(data=data):
                invalid("sitemap-diff", data, good)
