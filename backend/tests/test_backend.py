"""Unit tests for the inventory function. No AWS access: the DynamoDB client is an in-memory fake."""
import json
import os
import pathlib
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

import identity
import lambda_function as lf
from fakes import FakeDynamo
from models import (ConflictError, NotFoundError, ValidationError, parse_new_product, parse_product_update,
                    parse_quantity)
from repository import InventoryRepository

SIGNER = "arn:aws:elasticloadbalancing:af-south-1:ACCOUNT:loadbalancer/app/x/abc"
OWNER_A, OWNER_B = "11111111-aaaa-bbbb-cccc-aaaaaaaa0001", "22222222-aaaa-bbbb-cccc-bbbbbbbb0002"


def _keypair():
    key = ec.generate_private_key(ec.SECP256R1())
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return priv, pub.decode()


def _repo():
    return InventoryRepository(client=FakeDynamo(), table_name="t")


def _new(**kw):
    body = {"name": "Maize flour 2kg", "category": "Groceries", "price": 189.5, "starting_stock": 20,
            "low_stock_threshold": 5}
    body.update(kw)
    return parse_new_product(body)


class ValidationTests(unittest.TestCase):
    def test_new_product_defaults_and_cleaning(self):
        p = parse_new_product({"name": "  Sugar   1kg ", "price": "99.999"})
        self.assertEqual((p.name, p.category, str(p.price), p.starting_stock, p.low_stock_threshold),
                         ("Sugar 1kg", "Uncategorized", "100.00", 0, 10))

    def test_rejects_bad_input(self):
        for body in [{"name": "", "price": 1}, {"name": "<script>", "price": 1}, {"name": "x" * 101, "price": 1},
                     {"name": "ok", "price": -1}, {"name": "ok", "price": "abc"}, {"name": "ok", "price": True},
                     {"name": "ok", "price": 1, "starting_stock": 1.5}, {"name": "ok", "price": 1, "starting_stock": -1},
                     {"name": "ok", "price": 1, "low_stock_threshold": True}, {"name": "ok"}]:
            with self.assertRaises(ValidationError, msg=body):
                parse_new_product(body)

    def test_update_only_sent_fields_and_never_stock(self):
        self.assertEqual(set(parse_product_update({"name": "N", "current_stock": 5})), {"name"})
        with self.assertRaises(ValidationError):
            parse_product_update({"current_stock": 5})

    def test_quantity(self):
        self.assertEqual(parse_quantity({"quantity": 3}), 3)
        for body in [{}, {"quantity": 0}, {"quantity": -2}, {"quantity": 2.5}, {"quantity": "3"}, {"quantity": 10**7}]:
            with self.assertRaises(ValidationError, msg=body):
                parse_quantity(body)


class RepositoryTests(unittest.TestCase):
    def test_create_and_read_back(self):
        repo = _repo()
        product = repo.create_product(OWNER_A, _new())
        self.assertEqual(repo.get_product(OWNER_A, product["product_id"])["current_stock"], 20)
        self.assertEqual(len(repo.history(OWNER_A, product["product_id"])), 1)  # opening movement

    def test_owner_isolation(self):
        repo = _repo()
        product = repo.create_product(OWNER_A, _new())
        self.assertEqual(repo.list_products(OWNER_B), [])
        with self.assertRaises(NotFoundError):
            repo.get_product(OWNER_B, product["product_id"])
        with self.assertRaises(NotFoundError):
            repo.record_movement(OWNER_B, product["product_id"], "sale", 1)
        with self.assertRaises(NotFoundError):
            repo.delete_product(OWNER_B, product["product_id"])
        with self.assertRaises(NotFoundError):
            repo.update_product(OWNER_B, product["product_id"], {"name": "Hacked"})

    def test_sale_and_restock_keep_one_movement_per_change(self):
        repo = _repo()
        pid = repo.create_product(OWNER_A, _new())["product_id"]
        self.assertEqual(repo.record_movement(OWNER_A, pid, "sale", 8)["current_stock"], 12)
        self.assertEqual(repo.record_movement(OWNER_A, pid, "restock", 30)["current_stock"], 42)
        history = repo.history(OWNER_A, pid)
        self.assertEqual([m["resulting_stock"] for m in history], [42, 12, 20])  # newest first
        self.assertEqual([m["change_type"] for m in history], ["restock", "sale", "restock"])

    def test_cannot_oversell(self):
        repo = _repo()
        pid = repo.create_product(OWNER_A, _new(starting_stock=3))["product_id"]
        with self.assertRaises(ValidationError):
            repo.record_movement(OWNER_A, pid, "sale", 4)
        self.assertEqual(repo.get_product(OWNER_A, pid)["current_stock"], 3)

    def test_collision_is_retried_then_reported(self):
        repo = _repo()
        pid = repo.create_product(OWNER_A, _new())["product_id"]
        repo.client.fail_next_transaction = 2
        self.assertEqual(repo.record_movement(OWNER_A, pid, "sale", 1)["current_stock"], 19)
        repo.client.fail_next_transaction = 99
        with self.assertRaises(ConflictError):
            repo.record_movement(OWNER_A, pid, "sale", 1)
        self.assertEqual(repo.get_product(OWNER_A, pid)["current_stock"], 19)

    def test_update_search_and_sort(self):
        repo = _repo()
        a = repo.create_product(OWNER_A, _new(name="Zebra pens", category="Stationery"))
        repo.create_product(OWNER_A, _new(name="Apples", category="Fruit"))
        self.assertEqual([p["name"] for p in repo.list_products(OWNER_A)], ["Apples", "Zebra pens"])
        self.assertEqual([p["name"] for p in repo.list_products(OWNER_A, search="station")], ["Zebra pens"])
        updated = repo.update_product(OWNER_A, a["product_id"], {"price": parse_new_product({"name": "x", "price": 5}).price})
        self.assertEqual(updated["price"], 5)

    def test_delete_removes_product_and_its_history_only(self):
        repo = _repo()
        a = repo.create_product(OWNER_A, _new())["product_id"]
        b = repo.create_product(OWNER_A, _new(name="Other"))["product_id"]
        for _ in range(30):
            repo.record_movement(OWNER_A, a, "restock", 1)
        repo.delete_product(OWNER_A, a)
        self.assertEqual([k for k in repo.client.items if f"#{a}" in k[1]], [])
        self.assertEqual(len(repo.history(OWNER_A, b)), 1)

    def test_product_limit(self):
        repo = _repo()
        repo.max_products = 2
        repo.create_product(OWNER_A, _new(name="One"))
        repo.create_product(OWNER_A, _new(name="Two"))
        with self.assertRaises(ValidationError):
            repo.create_product(OWNER_A, _new(name="Three"))
        repo.create_product(OWNER_B, _new(name="Other shop"))  # limit is per owner

    def test_movements_expire_when_retention_set(self):
        repo = _repo()
        repo.retention_days = 10
        pid = repo.create_product(OWNER_A, _new())["product_id"]
        movement = next(i for k, i in repo.client.items.items() if k[1].startswith(f"MOVE#{pid}"))
        self.assertGreater(int(movement["expiresAt"]["N"]), time.time())
        repo.retention_days = 0
        pid2 = repo.create_product(OWNER_A, _new(name="Two"))["product_id"]
        movement2 = next(i for k, i in repo.client.items.items() if k[1].startswith(f"MOVE#{pid2}"))
        self.assertNotIn("expiresAt", movement2)


def _http(method, path, owner=OWNER_A, body=None, query=None):
    return {"routeKey": f"{method} {path}", "rawPath": path, "queryStringParameters": query,
            "requestContext": {"http": {"method": method}, "authorizer": {"jwt": {"claims": {"sub": owner}}}},
            "body": json.dumps(body) if body is not None else None}


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.repo = _repo()
        self.patches = [mock.patch.object(lf, "repository", return_value=self.repo),
                        mock.patch.dict(os.environ, {"AUTH_MODE": "jwt"})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def call(self, *a, **kw):
        out = lf.lambda_handler(_http(*a, **kw), None)
        return out["statusCode"], (json.loads(out["body"]) if out["body"] else None)

    def make(self, **kw):
        body = {"name": "Rice 5kg", "category": "Groceries", "price": 450, "starting_stock": 12, "low_stock_threshold": 4}
        body.update(kw)
        status, product = self.call("POST", "/api/v1/products", body=body)
        self.assertEqual(status, 201)
        return product

    def test_full_flow(self):
        product = self.make()
        pid = product["product_id"]
        self.assertEqual(self.call("GET", f"/api/v1/products/{pid}")[1]["current_stock"], 12)
        self.assertEqual(self.call("POST", f"/api/v1/products/{pid}/sale", body={"quantity": 9})[1]["current_stock"], 3)
        status, low = self.call("GET", "/api/v1/products/low-stock")
        self.assertEqual((status, [p["name"] for p in low]), (200, ["Rice 5kg"]))
        status, summary = self.call("GET", "/api/v1/summary")
        self.assertEqual((summary["products"], summary["low_stock"], summary["out_of_stock"], summary["stock_value"]), (1, 1, 0, 1350))
        self.assertEqual(self.call("PUT", f"/api/v1/products/{pid}", body={"name": "Rice 10kg"})[1]["name"], "Rice 10kg")
        self.assertEqual(len(self.call("GET", f"/api/v1/products/{pid}/history")[1]), 2)
        self.assertEqual(self.call("DELETE", f"/api/v1/products/{pid}"), (204, None))
        self.assertEqual(self.call("GET", f"/api/v1/products/{pid}")[0], 404)

    def test_isolation_through_the_api(self):
        pid = self.make()["product_id"]
        self.assertEqual(self.call("GET", f"/api/v1/products/{pid}", owner=OWNER_B)[0], 404)
        self.assertEqual(self.call("GET", "/api/v1/products", owner=OWNER_B)[1], [])
        self.assertEqual(self.call("POST", f"/api/v1/products/{pid}/sale", owner=OWNER_B, body={"quantity": 1})[0], 404)

    def test_error_codes(self):
        pid = self.make(starting_stock=1)["product_id"]
        self.assertEqual(self.call("POST", "/api/v1/products", body={"name": "x"})[0], 422)
        self.assertEqual(self.call("POST", f"/api/v1/products/{pid}/sale", body={"quantity": 5})[0], 422)
        self.assertEqual(self.call("GET", "/api/v1/products/not-a-uuid")[0], 404)
        self.assertEqual(self.call("GET", "/api/v1/products/00000000-0000-0000-0000-00000000000z")[0], 404)
        self.assertEqual(self.call("GET", "/api/v1/nope")[0], 404)
        self.assertEqual(self.call("PATCH", "/api/v1/products")[0], 404)
        self.assertEqual(self.call("GET", "/api/v1/products", query={"search": "x" * 101})[0], 422)

    def test_bad_json_and_unexpected_failure(self):
        event = _http("POST", "/api/v1/products")
        event["body"] = "{not json"
        self.assertEqual(lf.lambda_handler(event, None)["statusCode"], 400)
        with mock.patch.object(self.repo, "list_products", side_effect=RuntimeError("secret detail")):
            out = lf.lambda_handler(_http("GET", "/api/v1/products"), None)
        self.assertEqual(out["statusCode"], 500)
        self.assertNotIn("secret", out["body"])

    def test_missing_subject_is_unauthorised(self):
        event = _http("GET", "/api/v1/products", owner="")
        self.assertEqual(lf.lambda_handler(event, None)["statusCode"], 401)

    def test_response_headers(self):
        out = lf.lambda_handler(_http("GET", "/api/v1/products"), None)
        self.assertEqual(out["headers"]["Cache-Control"], "no-store")
        self.assertNotIn("Access-Control-Allow-Origin", out["headers"])


class AuthModeTests(unittest.TestCase):
    """The two entry paths must not be usable to reach each other."""

    def setUp(self):
        self.repo = _repo()
        self.priv, self.pub = _keypair()
        identity._KEY_CACHE.clear()
        identity._KEY_CACHE["kid-1234567890"] = self.pub
        self.p = mock.patch.object(lf, "repository", return_value=self.repo)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def token(self, sub=OWNER_A, signer=SIGNER, alg="ES256", exp=300, key=None):
        claims = {"sub": sub, "exp": int(time.time()) + exp}
        return jwt.encode(claims, key or self.priv, algorithm=alg, headers={"kid": "kid-1234567890", "signer": signer})

    def direct(self, token, **env):
        base = {"AUTH_MODE": "alb", "ALB_ARN": SIGNER, "ALB_REGION": "af-south-1"}
        base.update(env)
        event = {"method": "GET", "path": "/api/v1/products", "oidcData": token}
        with mock.patch.dict(os.environ, base):
            return lf.lambda_handler(event, None)["statusCode"]

    def test_valid_token_is_accepted(self):
        self.assertEqual(self.direct(self.token()), 200)

    def test_token_owner_decides_the_partition(self):
        pid = self.repo.create_product(OWNER_A, _new())["product_id"]
        event = {"method": "GET", "path": f"/api/v1/products/{pid}", "oidcData": self.token(sub=OWNER_B)}
        with mock.patch.dict(os.environ, {"AUTH_MODE": "alb", "ALB_ARN": SIGNER, "ALB_REGION": "af-south-1"}):
            self.assertEqual(lf.lambda_handler(event, None)["statusCode"], 404)

    def test_forged_expired_wrong_signer_and_wrong_algorithm_are_rejected(self):
        other_priv, _ = _keypair()
        self.assertEqual(self.direct(self.token(key=other_priv)), 401)
        self.assertEqual(self.direct(self.token(exp=-10)), 401)
        self.assertEqual(self.direct(self.token(signer="arn:other")), 401)
        self.assertEqual(self.direct("garbage"), 401)
        self.assertEqual(self.direct(""), 401)
        self.assertEqual(self.direct(jwt.encode({"sub": OWNER_A, "exp": int(time.time()) + 99}, "k" * 40, algorithm="HS256",
                                                 headers={"kid": "kid-1234567890", "signer": SIGNER})), 401)

    def test_kid_cannot_inject_a_url(self):
        token = jwt.encode({"sub": OWNER_A, "exp": int(time.time()) + 99}, self.priv, algorithm="ES256",
                           headers={"kid": "../../evil", "signer": SIGNER})
        self.assertEqual(self.direct(token), 401)

    def test_alb_mode_refuses_api_gateway_shaped_events(self):
        """A caller with invoke rights must not be able to name an owner by faking authorizer claims."""
        with mock.patch.dict(os.environ, {"AUTH_MODE": "alb", "ALB_ARN": SIGNER}):
            out = lf.lambda_handler(_http("GET", "/api/v1/products", owner=OWNER_A), None)
        self.assertEqual(out["statusCode"], 400)

    def test_jwt_mode_refuses_direct_events(self):
        with mock.patch.dict(os.environ, {"AUTH_MODE": "jwt", "ALB_ARN": SIGNER, "ALB_REGION": "af-south-1"}):
            event = {"method": "GET", "path": "/api/v1/products", "oidcData": self.token()}
            self.assertEqual(lf.lambda_handler(event, None)["statusCode"], 400)

    def test_unset_mode_fails_closed(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AUTH_MODE", None)
            self.assertEqual(lf.lambda_handler(_http("GET", "/api/v1/products"), None)["statusCode"], 400)


if __name__ == "__main__":
    unittest.main()
