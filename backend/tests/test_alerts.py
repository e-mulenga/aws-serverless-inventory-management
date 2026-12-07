"""Tests for the DynamoDB stream alert function."""
import os
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import alerts


def _image(stock, threshold, entity="PRODUCT", name="Rice 5kg"):
    return {"entity": {"S": entity}, "name": {"S": name}, "category": {"S": "Groceries"}, "price": {"N": "450.00"},
            "current_stock": {"N": str(stock)}, "low_stock_threshold": {"N": str(threshold)}}


def _record(old, new, event="MODIFY", seq="1"):
    return {"eventName": event, "dynamodb": {"OldImage": old, "NewImage": new, "SequenceNumber": seq}}


class FakeSns:
    def __init__(self, fail_for=()):
        self.published, self.fail_for = [], set(fail_for)

    def publish(self, TopicArn, Subject, Message):
        if Subject in self.fail_for:
            raise RuntimeError("throttled")
        self.published.append((TopicArn, Subject, Message))


class CrossingTests(unittest.TestCase):
    def test_alert_when_crossing_the_threshold(self):
        facts = alerts.crossed_low_stock(_record(_image(6, 5), _image(5, 5)))
        self.assertEqual((facts["name"], facts["stock"], facts["threshold"]), ("Rice 5kg", 5, 5))

    def test_no_alert_when_already_low_or_still_fine(self):
        self.assertIsNone(alerts.crossed_low_stock(_record(_image(4, 5), _image(3, 5))))
        self.assertIsNone(alerts.crossed_low_stock(_record(_image(20, 5), _image(10, 5))))

    def test_no_alert_for_restock_threshold_edit_inserts_deletes_or_movements(self):
        self.assertIsNone(alerts.crossed_low_stock(_record(_image(2, 5), _image(40, 5))))
        self.assertIsNone(alerts.crossed_low_stock(_record(_image(8, 5), _image(8, 10))))
        self.assertIsNone(alerts.crossed_low_stock(_record(None, _image(1, 5), event="INSERT")))
        self.assertIsNone(alerts.crossed_low_stock(_record(_image(6, 5), None, event="REMOVE")))
        self.assertIsNone(alerts.crossed_low_stock(_record(_image(6, 5, "MOVEMENT"), _image(1, 5, "MOVEMENT"))))

    def test_malformed_images_are_ignored(self):
        self.assertIsNone(alerts.crossed_low_stock({"eventName": "MODIFY", "dynamodb": {}}))
        bad = _image(1, 5)
        del bad["current_stock"]
        self.assertIsNone(alerts.crossed_low_stock(_record(_image(9, 5), bad)))

    def test_message_text(self):
        subject, body = alerts.message_for({"name": "Rice", "category": "G", "stock": 0, "threshold": 4, "price": "450.00"}, "KES")
        self.assertTrue(subject.startswith("Out of stock"))
        self.assertIn("KES 450.00", body)


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.sns = FakeSns()
        self.patches = [mock.patch.object(alerts, "_client", return_value=self.sns),
                        mock.patch.dict(os.environ, {"ALERT_TOPIC_ARN": "arn:topic", "CURRENCY_CODE": "ZAR"})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_publishes_once_per_crossing(self):
        event = {"Records": [_record(_image(6, 5), _image(5, 5), seq="1"), _record(_image(5, 5), _image(4, 5), seq="2")]}
        out = alerts.lambda_handler(event, None)
        self.assertEqual(out, {"batchItemFailures": []})
        self.assertEqual(len(self.sns.published), 1)
        self.assertIn("ZAR", self.sns.published[0][2])

    def test_failed_records_are_reported_individually(self):
        self.sns.fail_for = {"Low stock: Bad"}
        event = {"Records": [_record(_image(6, 5, name="Good"), _image(5, 5, name="Good"), seq="10"),
                             _record(_image(6, 5, name="Bad"), _image(5, 5, name="Bad"), seq="11")]}
        out = alerts.lambda_handler(event, None)
        self.assertEqual(out, {"batchItemFailures": [{"itemIdentifier": "11"}]})
        self.assertEqual(len(self.sns.published), 1)


if __name__ == "__main__":
    unittest.main()
