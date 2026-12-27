import unittest
from audit_mio_realtime_crosswalk import code_index, map_code, station_label, platform_label, active_services, parse_log


class Tests(unittest.TestCase):
    def test_exact_variants(self):
        index = code_index([{"route_short_name": "A12A", "route_id": "3121"},
                            {"route_short_name": "A12B", "route_id": "3122"}])
        self.assertEqual(map_code(index, "a12b"), "3122")
        self.assertIsNone(map_code(index, "A12"))
        self.assertIsNone(map_code(index, "A12C"))

    def test_duplicate_rejected(self):
        index = code_index([{"route_short_name": "E21", "route_id": "421"},
                            {"route_short_name": "E21", "route_id": "other"}])
        self.assertIsNone(map_code(index, "E21"))

    def test_terminal_names(self):
        self.assertNotEqual(platform_label("Menga C4"), platform_label("Menga C2"))
        self.assertEqual(station_label("Menga C4"), station_label("Menga C2"))

    def test_calendar_exception(self):
        calendar = [{"service_id": "S", "start_date": "20261201", "end_date": "20261231", "saturday": "1"}]
        exceptions = [{"date": "20261226", "service_id": "S", "exception_type": "2"},
                      {"date": "20261226", "service_id": "F", "exception_type": "1"}]
        self.assertEqual(active_services(calendar, exceptions, "20261226"), {"F"})

    def test_log_parsing(self):
        self.assertEqual(parse_log("LINES vs GTFS: Not in GTFS: ['A12B', 'E21']")[0],
                         ["A12B", "E21"])


if __name__ == "__main__":
    unittest.main()
