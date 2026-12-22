import unittest

from support import check, invalid


SKILL = "openapi-breaks"


def content(schema):
    return {"application/json": {"schema": schema}}


def orders(request=None, response=None):
    created = {"description": "Order created"}
    if response is not None:
        created["content"] = content(response)
    post = {"responses": {"201": created}}
    if request is not None:
        post["requestBody"] = {"content": content(request)}
    return {"openapi": "3.1.0", "info": {"title": "Orders", "version": "1"},
            "paths": {"/orders": {"post": post}}}


def parameter(required, name="region"):
    return {"name": name, "in": "query", "required": required, "schema": {"type": "string"}}


def codes(before, after):
    return sorted(row["code"] for row in check(SKILL, before, after))


class OpenApiChanges(unittest.TestCase):
    def test_route_and_method_removal_are_not_double_counted(self):
        empty = orders()
        empty["paths"] = {}
        retained = orders()
        retained["paths"]["/orders"] = {}
        self.assertEqual(codes(orders(), empty), ["path-removed"])
        self.assertEqual(codes(orders(), retained), ["operation-removed"])
        self.assertEqual(codes(empty, orders()), [])

    def test_operation_overrides_common_parameter_by_location_and_name(self):
        base, candidate = orders(), orders()
        path = candidate["paths"]["/orders"]
        path["parameters"] = [parameter(True)]
        path["post"]["parameters"] = [parameter(False)]
        self.assertEqual(codes(base, candidate), [])
        path["post"]["parameters"][0]["in"] = "header"
        rows = check(SKILL, base, candidate)
        self.assertEqual([(r["code"], r["path"]) for r in rows],
                         [("required-parameter", "POST /orders/parameters/query/region")])
        path["parameters"] = [parameter(False)]
        path["post"]["parameters"] = [parameter(True)]
        self.assertEqual(codes(base, candidate), ["required-parameter"])

    def test_body_presence_and_content_are_separate(self):
        candidate = orders(request={})
        candidate["paths"]["/orders"]["post"]["requestBody"]["required"] = True
        self.assertEqual(codes(orders(request={}), candidate), ["required-body"])
        self.assertEqual(codes(candidate, orders(request={})), [])
        self.assertEqual(codes(orders(response={}), orders()), ["json-removed"])

    def test_success_codes_not_error_codes(self):
        base, candidate = orders(), orders()
        base["paths"]["/orders"]["post"]["responses"]["409"] = {"description": "Conflict"}
        self.assertEqual(codes(base, candidate), [])
        candidate["paths"]["/orders"]["post"]["responses"] = {"202": {"description": "Queued"}}
        self.assertEqual(codes(base, candidate), ["status-removed"])

    def test_required_direction_in_nested_arrays(self):
        optional = {"type": "array", "items": {"type": "object"}}
        required = {"type": "array", "items": {"type": "object", "required": ["sku"]}}
        self.assertEqual(codes(orders(optional, required), orders(required, optional)),
                         ["required-field", "response-field"])
        self.assertEqual(codes(orders(required, optional), orders(optional, required)), [])

    def test_directional_types_across_dialects(self):
        nullable = orders({"type": "string", "nullable": True}, {"type": "integer"})
        nullable["openapi"] = "3.0.3"
        same = orders({"type": ["null", "string"]}, {"type": "integer"})
        changed = orders({"type": "string"}, {"type": "number"})
        self.assertEqual(codes(nullable, same), [])
        self.assertEqual(codes(nullable, changed), ["request-type", "response-type"])
        self.assertEqual(codes(changed, nullable), [])

    def test_enum_values_not_order_or_python_boolean_coercion(self):
        base = orders({"enum": [True, 1]})
        self.assertEqual(codes(base, orders({"enum": [1.0, True, False]})), [])
        self.assertEqual(codes(base, orders({"enum": [1]})), ["request-enum"])
        self.assertEqual(codes(base, orders({})), [])

    def test_direction_specific_fields(self):
        generated = {"required": ["id"], "properties": {"id": {"readOnly": True}}}
        private = {"required": ["memo"], "properties": {"memo": {"writeOnly": True}}}
        self.assertEqual(codes(orders({}, private), orders(generated, {})), [])

    def test_pointer_escapes_and_inline_equivalence(self):
        ref = {"$ref": "#/x-contracts/order~1id~0%20type"}
        base = orders(response={"properties": {"id": ref}})
        base["x-contracts"] = {"order/id~ type": {"type": "string"}}
        self.assertEqual(codes(base, orders(response={"properties": {"id": {"type": "string"}}})), [])
        self.assertEqual(codes(base, orders(response={"properties": {"id": {"type": "integer"}}})),
                         ["response-type"])

    def test_recursive_and_external_edges_preserve_sibling_checks(self):
        ref = {"$ref": "#/components/schemas/Order"}
        doc = orders(request=ref)
        doc["components"] = {"schemas": {"Order": {
            "required": ["item"], "properties": {"next": ref, "tax": {"$ref": "tax.json#/Tax"}}
        }}}
        rows = check(SKILL, orders({}), doc)
        self.assertEqual(sorted(r["code"] for r in rows), ["external-ref", "recursive-ref", "required-field"])
        self.assertTrue(any(r["path"].endswith("/properties/tax") for r in rows))

    def test_malformed_inputs_on_either_side(self):
        for bad in ([], {}, dict(orders(), openapi="2.0"), dict(orders(), paths=[]),
                    dict(orders(), paths={"/orders": {"post": {"responses": {}}}}),
                    orders({"required": "item"}), orders({"type": ["object", 3]}),
                    orders({"$ref": "#/missing"}), orders(response={"$ref": "#/a~2"}),
                    orders({"enum": "small"})):
            with self.subTest(bad=bad):
                invalid(SKILL, orders(), bad)
        bad = orders()
        bad["paths"]["/orders"]["parameters"] = [parameter("false")]
        invalid(SKILL, bad, orders())
