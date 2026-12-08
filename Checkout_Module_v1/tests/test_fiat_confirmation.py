"""Run from Checkout_Module_v1: python -m unittest discover -s tests."""
import os
import unittest

# Never initialize the real checkout database while importing the app for tests.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from models import Base, OrderDB
from app import _confirm_paid_stripe_session


class FiatConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.db.add(OrderDB(
            id="test", order_id="order-test", product_id="PP-AC-CER-BAS-001",
            app_type="alpha_certsig", final_price_usd=25.00, payment_method="fiat",
            status="pending", stripe_session_id="cs_test"
        ))
        self.db.commit()
        self.session = {
            "id": "cs_test", "mode": "payment", "currency": "usd",
            "amount_total": 2500, "payment_status": "paid",
            "payment_intent": "pi_test",
            "metadata": {"order_id": "order-test", "product_id": "PP-AC-CER-BAS-001",
                         "app_type": "alpha_certsig"}
        }

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def row(self):
        self.db.expire_all()
        return self.db.query(OrderDB).filter_by(order_id="order-test").one()

    def test_paid_session_and_duplicate(self):
        self.assertEqual(_confirm_paid_stripe_session(self.session, self.db)["status"], "fiat_confirmed")
        first = self.row().confirmed_at
        self.assertEqual(_confirm_paid_stripe_session(self.session, self.db)["status"], "fiat_confirmed")
        self.assertEqual(self.row().confirmed_at, first)
        self.assertEqual(self.row().stripe_payment_intent_id, "pi_test")
        self.assertEqual(self.db.query(OrderDB).count(), 1)

    def test_unpaid_cannot_confirm(self):
        self.session["payment_status"] = "unpaid"
        self.assertEqual(_confirm_paid_stripe_session(self.session, self.db)["status"], "fiat_pending")
        self.assertEqual(self.row().status, "pending")

    def test_mismatched_amount_or_session_rejected(self):
        for key, value in (("amount_total", 2400), ("id", "wrong"), ("currency", "eur")):
            with self.subTest(key=key):
                with self.assertRaises(HTTPException):
                    _confirm_paid_stripe_session({**self.session, key: value}, self.db)
                self.assertEqual(self.row().status, "pending")

    def test_conflicting_payment_intent_rejected(self):
        _confirm_paid_stripe_session(self.session, self.db)
        with self.assertRaises(HTTPException):
            _confirm_paid_stripe_session({**self.session, "payment_intent": "other"}, self.db)


if __name__ == "__main__":
    unittest.main()
