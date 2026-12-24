"""Offline transport tests: no live API key, phone, email, or paid provider calls."""
import importlib.util
import pathlib
import sys
import types
import unittest
from unittest.mock import Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_adapter(filename, config):
    app = types.SimpleNamespace(config=config, logger=Mock())
    req = Mock()
    with patch.dict(sys.modules, {"flask": types.SimpleNamespace(current_app=app), "requests": req}):
        spec = importlib.util.spec_from_file_location("offline_" + filename, ROOT / "services" / (filename + ".py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module, req


class AdapterTests(unittest.TestCase):
    def test_google_search_sorts_prevents_remote_and_closed_results(self):
        service, req = load_adapter("google_places_service", {"GOOGLE_MAPS_API_KEY": "test"})
        def place(id, lat, status="OPERATIONAL"):
            return {"id": id, "displayName": {"text": id},
                    "location": {"latitude": lat, "longitude": 78.4},
                    "businessStatus": status, "nationalPhoneNumber": "040 12345678"}
        req.post.return_value.json.return_value = {"places": [
            place("far", 18), place("second", 17.43), place("closed", 17.42, "CLOSED_PERMANENTLY"),
            place("nearest", 17.401), place("nearest", 17.401)]}
        result = service.nearby_places(17.4, 78.4, 10)
        self.assertEqual([p["name"] for p in result], ["nearest","second"])
        self.assertNotIn("price", result[0])
        self.assertFalse(result[0]["is_registered"])
        self.assertEqual(req.post.call_args.kwargs["json"]["rankPreference"], "DISTANCE")

    def test_parts_text_search(self):
        service, req = load_adapter("google_places_service", {"GOOGLE_MAPS_API_KEY": "test"})
        req.post.return_value.json.return_value = {}
        service.nearby_places(17.4, 78.4, 10, "parts", "air filter")
        self.assertTrue(req.post.call_args.args[0].endswith("searchText"))
        self.assertIn("air filter", req.post.call_args.kwargs["json"]["textQuery"])

    def test_missing_key(self):
        service, req = load_adapter("google_places_service", {})
        self.assertIsNone(service.geocode_address("Test address"))
        with self.assertRaises(RuntimeError):
            service.nearby_places(17.4, 78.4, 10)
        req.post.assert_not_called()

    def test_geocode_v4_demo_key_in_header_not_url(self):
        service, req = load_adapter("google_places_service", {"GOOGLE_MAPS_API_KEY": "test"})
        req.get.return_value.json.return_value = {"results": [{
            "location": {"latitude": 17.4, "longitude": 78.4},
            "addressComponents": [
                {"longText": "Hyderabad", "types": ["locality"]},
                {"longText": "500001", "types": ["postal_code"]},
            ]
        }]}
        result = service.geocode_address("Hyderabad, India")
        self.assertEqual(result["city"], "Hyderabad")
        self.assertEqual(result["pincode"], "500001")
        self.assertEqual(result["lat"], 17.4)
        self.assertIn("geocode.googleapis.com/v4/geocode/address/", req.get.call_args.args[0])
        self.assertNotIn("key", req.get.call_args.kwargs["params"])
        self.assertEqual(req.get.call_args.kwargs["headers"]["X-Goog-Api-Key"], "test")
        req.get.return_value.json.return_value = {"results": []}
        self.assertIsNone(service.geocode_address("Unknown"))

    def test_osm_fallback_uses_actual_businesses_and_does_not_invent_prices(self):
        service, req = load_adapter("osm_places_service", {})
        req.post.return_value.json.return_value = {"elements": [
            {"type": "way", "id": 1, "center": {"lat": 17.405, "lon": 78.4},
             "tags": {"name": "Example parts", "contact:phone": "+919876543210"}},
            {"type": "node", "id": 2, "lat": 18, "lon": 78.4, "tags": {"name": "Too far"}},
            {"type": "node", "id": 3, "lat": 17.4, "lon": 78.4, "tags": {}},
        ]}
        results = service.nearby_osm_places(17.4, 78.4, 10, "parts")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source"], "osm")
        self.assertEqual(results[0]["phone"], "+919876543210")
        self.assertNotIn("price", results[0])
        self.assertIsNone(results[0]["rating_avg"])
        self.assertFalse(results[0]["is_registered"])
        self.assertIn('shop"="car_parts', req.post.call_args.kwargs["data"]["data"])
        self.assertEqual(service.nearby_osm_places(17.4, 78.4, 10, "parts"), results)
        req.post.assert_called_once()

    def test_sms_normalization(self):
        service, _ = load_adapter("sms_service", {})
        self.assertEqual(service.normalize_indian_mobile("9876543210"), "+919876543210")
        self.assertEqual(service.normalize_indian_mobile("+91 98765 43210"), "+919876543210")
        self.assertIsNone(service.normalize_indian_mobile("04012345678"))

    def test_sms_disabled_and_provider_acceptance(self):
        config = {"TWILIO_SID": "AC-test", "TWILIO_TOKEN": "test", "TWILIO_FROM": "TEST"}
        service, req = load_adapter("sms_service", config)
        self.assertFalse(service.send_sms("9876543210", "Test"))
        req.post.assert_not_called()
        config["NOTIFICATION_SMS_ENABLED"] = True
        req.post.return_value.status_code = 201
        req.post.return_value.json.return_value = {"sid": "SM-test"}
        self.assertTrue(service.send_sms("9876543210", "Test"))
        self.assertEqual(req.post.call_args.kwargs["data"]["To"], "+919876543210")
        req.post.return_value.status_code = 400
        self.assertFalse(service.send_sms("9876543210", "Test"))

    def test_email_http_transport_and_disabled_mode(self):
        config = {"MAIL_SENDER": "sender@example.com"}
        service, req = load_adapter("email_service", config)
        self.assertFalse(service.send_email("person@example.com", "Subject", "Body"))
        req.post.assert_not_called()
        config["BREVO_API_KEY"] = "test"
        req.post.return_value.status_code = 201
        req.post.return_value.json.return_value = {"messageId": "test"}
        self.assertTrue(service.send_email("person@example.com", "Subject", "Body"))
        self.assertEqual(req.post.call_args.kwargs["json"]["to"], [{"email": "person@example.com"}])
        req.post.return_value.status_code = 403
        self.assertFalse(service.send_email("person@example.com", "Subject", "Body"))


if __name__ == "__main__":
    unittest.main()
