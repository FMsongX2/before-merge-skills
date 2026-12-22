import unittest

from support import check, invalid


SKILL = "python-api-diff"


class PythonApiDiffTests(unittest.TestCase):
    def changes(self, before, after):
        return {(item["code"], item["path"]) for item in check(SKILL, before, after)}

    def signatures(self, old, new):
        return self.changes(f"def ship({old}): pass", f"def ship({new}): pass")

    def test_keyword_and_positional_paths(self):
        for old, new, expected in [
            ("item", "item, /", {("positional-required", "ship"), ("keyword-removed", "ship:item")}),
            ("item", "*, item", {("positional-limit", "ship"), ("argument-required", "ship:item")}),
            ("item, *, zone=None", "item, *, region=None", {("keyword-removed", "ship:zone")}),
            ("item, *, zone=None", "item, *, zone", {("argument-required", "ship:zone")}),
            ("item, *others", "item", {("positional-limit", "ship")}),
            ("item, **opts", "item", {("kwargs-removed", "ship")}),
            ("item, **opts", "item, *, zone, **opts", {("argument-required", "ship:zone")}),
            ("item, *args, **opts", "item, zone=None, *args, **opts", {("duplicate-binding", "ship:zone")}),
            ("item, zone=None", "zone=None, item=None", {("duplicate-binding", "ship:zone")}),
        ]:
            with self.subTest(old=old, new=new):
                self.assertEqual(self.signatures(old, new), expected)

    def test_old_call_shapes_preserved(self):
        for old, new in [
            ("sku, /", "item, /, *, zone=None"),
            ("sku, /", "item"),
            ("*, zone", "zone"),
            ("item, *, zone=None", "item, **opts"),
            ("item, **opts", "item, zone=None, **opts"),
            ("item, *others, **opts", "item=None, *items, **kwargs"),
            ("item, *, a, b", "item, *, b, a=None"),
            ("item=1", "item=2"),
        ]:
            with self.subTest(old=old, new=new):
                self.assertEqual(self.signatures(old, new), set())

    def test_constructor_and_method_receivers(self):
        before = """class Box:
    @classmethod
    def load(cls, src): pass
    @staticmethod
    def pack(item): pass
    def unpack(self): pass
    def _private(self): pass
"""
        after = """class Box:
    def __init__(self, size): pass
    @classmethod
    async def load(owner, src): pass
    @staticmethod
    def pack(item, /): pass
"""
        self.assertEqual(self.changes(before, after), {
            ("argument-required", "Box.__init__:size"), ("async-changed", "Box.load"),
            ("positional-required", "Box.pack"), ("keyword-removed", "Box.pack:item"),
            ("method-removed", "Box.unpack"),
        })

    def test_static_exports_override_visibility(self):
        body = "def _public(): pass\ndef hidden(): pass\n"
        self.assertEqual(self.changes("__all__ = ('_public',)\n" + body, "__all__ = []\n" + body),
                         {("export-removed", "_public")})
        self.assertEqual(self.changes(body, "def hidden(): pass"), set())

    def test_never_loads_module_or_evaluates_defaults(self):
        source = "raise RuntimeError('must not run')\ndef ship(zone=unknown()): pass"
        self.assertEqual(self.changes(source, "def ship(zone): pass"), {("argument-required", "ship:zone")})

    def test_opaque_decorators_and_overload_stubs(self):
        old = "@overload\ndef ship(item): ...\n@overload\ndef ship(item, zone): ..."
        self.assertEqual(self.changes(old, "@wrapper\ndef ship(): pass"), set())

    def test_invalid_or_unsupported(self):
        for source in ["def broken(:", "def ship(x, x): pass", "__all__ = names()",
                       "__all__ = [1]", "__all__ = []\n__all__.append('ship')"]:
            with self.subTest(source=source):
                invalid(SKILL, "", source)
