"""Test assistant retrieval, scoping and safety without live services or credentials."""
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import MagicMock, Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]

def load_assistant():
    names = "Garage Invoice Order OrderItem Product ServiceBooking ServiceCatalog TowingRequest Vehicle".split()
    models = types.SimpleNamespace(**{name: MagicMock() for name in names})
    models.Product.stock_quantity.__gt__.return_value = Mock()
    requests = Mock()
    app = types.SimpleNamespace(config={"TESTING": True})
    with patch.dict(sys.modules, {"models": models, "flask": types.SimpleNamespace(current_app=app), "requests": requests}):
        spec = importlib.util.spec_from_file_location("offline_assistant", ROOT / "services" / "assistant_service.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module, models, requests

class AssistantTests(unittest.TestCase):
    def test_critical_safety_takes_priority_over_cost(self):
        assistant, _, requests = load_assistant()
        result = assistant.generate_assistant_reply("My vehicle is overheating; what is the cost?")
        self.assertEqual(result["source"], "safety")
        self.assertIn("/roadside", [a["url"] for a in result["actions"]])
        requests.post.assert_not_called()

    def test_guest_cannot_read_private_booking_records(self):
        assistant, models, _ = load_assistant()
        result = assistant.generate_assistant_reply("my booking")
        self.assertEqual(result["source"], "account_required")
        models.ServiceBooking.query.filter_by.assert_not_called()

    def test_authenticated_booking_retrieval_is_scoped(self):
        assistant, models, _ = load_assistant()
        rows = models.ServiceBooking.query.filter_by.return_value.order_by.return_value.limit.return_value
        rows.all.return_value = [types.SimpleNamespace(booking_code="BK-123", status="Booking submitted", scheduled_date="2027-01-10", time_slot="09:00 AM")]
        result = assistant.generate_assistant_reply("track service", user_id=77)
        models.ServiceBooking.query.filter_by.assert_called_once_with(user_id=77)
        self.assertEqual(result["source"], "account_database")
        self.assertIn("BK-123", result["reply"])

    def test_multilingual_nearby_instructions(self):
        assistant, _, _ = load_assistant()
        for language, message in [("en","nearby shops"), ("hi","पास में"), ("te","సమీప షాపులు")]:
            with self.subTest(language=language):
                result = assistant.generate_assistant_reply(message, language=language)
                self.assertEqual(result["source"], "platform_navigation")
                self.assertEqual(result["actions"][0]["url"], "/nearby-mechanics")
                self.assertTrue(result["reply"])

    def test_catalog_price_is_labelled_demo(self):
        assistant, models, _ = load_assistant()
        rows = models.Product.query.filter_by.return_value.filter.return_value.order_by.return_value.limit.return_value
        rows.all.return_value = [types.SimpleNamespace(id=7, name="Air Filter", brand="Example", oem_part_number="F1", category=types.SimpleNamespace(name="Filters"), selling_price=299, is_demo=True)]
        result = assistant.generate_assistant_reply("air filter price")
        self.assertIn("299.00", result["reply"])
        self.assertIn("Demo listing", result["reply"])
        self.assertEqual(result["source"], "catalog_database")

    def test_external_ai_disabled_without_consent(self):
        assistant, _, requests = load_assistant()
        assistant.generate_assistant_reply("Explain automotive transmission", external_ai=False)
        requests.post.assert_not_called()

if __name__ == "__main__":
    unittest.main()
