"""Tests for the inventory client. The Lambda client is a fake."""
import io
import json
import os
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import api_client


class FakeLambda:
    def __init__(self, status=200, body=None, function_error=None, raises=None, raw=None):
        self.status, self.body, self.function_error, self.raises, self.raw = status, body, function_error, raises, raw
        self.calls = []

    def invoke(self, **kwargs):
        self.calls.append(kwargs)
        if self.raises:
            raise self.raises
        payload = self.raw if self.raw is not None else json.dumps({"statusCode": self.status, "body": json.dumps(self.body) if self.body is not None else ""})
        out = {"Payload": io.BytesIO(payload.encode())}
        if self.function_error:
            out["FunctionError"] = self.function_error
        return out


class ClientTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"INVENTORY_FUNCTION_NAME": "inv-dev-api"})
        p.start()
        self.addCleanup(p.stop)

    def test_request_shape_and_token_forwarding(self):
        fake = FakeLambda(body=[{"name": "x"}])
        self.assertEqual(api_client.list_products("TOKEN", "rice", client=fake), [{"name": "x"}])
        sent = json.loads(fake.calls[0]["Payload"])
        self.assertEqual((fake.calls[0]["FunctionName"], sent["method"], sent["path"], sent["oidcData"], sent["query"]),
                         ("inv-dev-api", "GET", "/api/v1/products", "TOKEN", {"search": "rice"}))

    def test_movement_validates_kind_and_sends_quantity(self):
        fake = FakeLambda(body={"current_stock": 1})
        api_client.record_movement("T", "abc", "sale", 3, client=fake)
        sent = json.loads(fake.calls[0]["Payload"])
        self.assertEqual((sent["path"], sent["body"]), ("/api/v1/products/abc/sale", {"quantity": 3}))
        with self.assertRaises(api_client.ApiError):
            api_client.record_movement("T", "abc", "steal", 1, client=fake)

    def test_delete_returns_nothing_on_204(self):
        self.assertIsNone(api_client.delete_product("T", "abc", client=FakeLambda(status=204)))

    def test_error_status_surfaces_the_message(self):
        with self.assertRaises(api_client.ApiError) as ctx:
            api_client.list_products("T", client=FakeLambda(status=422, body={"error": "Not enough stock"}))
        self.assertEqual((str(ctx.exception), ctx.exception.status_code), ("Not enough stock", 422))

    def test_failures_are_wrapped_without_leaking_internals(self):
        for fake in [FakeLambda(raises=RuntimeError("secret arn")), FakeLambda(function_error="Unhandled"),
                     FakeLambda(raw="not json")]:
            with self.assertRaises(api_client.ApiError) as ctx:
                api_client.list_products("T", client=fake)
            self.assertNotIn("secret", str(ctx.exception))

    def test_list_shape_is_checked(self):
        with self.assertRaises(api_client.ApiError):
            api_client.list_products("T", client=FakeLambda(body={"not": "a list"}))
        with self.assertRaises(api_client.ApiError):
            api_client.summary("T", client=FakeLambda(body=[1]))

    def test_missing_function_name(self):
        with mock.patch.dict(os.environ, {"INVENTORY_FUNCTION_NAME": ""}):
            with self.assertRaises(api_client.ApiError):
                api_client.list_products("T")


if __name__ == "__main__":
    unittest.main()
