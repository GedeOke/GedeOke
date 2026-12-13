from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from scripts.generate_pulse import (
    PulseMetrics,
    compute_segment_widths,
    render_pulse_svg,
    write_pulse_assets,
)


class GeneratePulseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sample = PulseMetrics(
            username="GedeOke",
            public_repos=27,
            contributions_12m=48,
            since_year=2021,
            languages=(
                ("Python", 9),
                ("Jupyter Notebook", 6),
                ("JavaScript", 4),
                ("HTML", 2),
                ("TypeScript", 1),
            ),
        )

    def test_render_dark_and_light_produce_valid_xml(self) -> None:
        for mode in ("dark", "light"):
            svg = render_pulse_svg(self.sample, mode)
            root = ET.fromstring(svg)
            self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertIn(">27<", svg)
            self.assertIn(">48<", svg)
            self.assertIn(">2021<", svg)
            self.assertNotIn("\u2014", svg)

    def test_segment_widths_sum_exactly_to_bar_width(self) -> None:
        widths = compute_segment_widths([9, 6, 4, 2, 1], 788)
        self.assertEqual(len(widths), 5)
        self.assertAlmostEqual(sum(widths), 788.0, places=2)

    def test_empty_languages_still_produces_valid_svg(self) -> None:
        empty = PulseMetrics("GedeOke", 0, 0, 2021, ())
        svg = render_pulse_svg(empty, "dark")
        ET.fromstring(svg)
        self.assertIn("No public language data yet", svg)

    def test_xml_escaping_for_special_language_names(self) -> None:
        special = PulseMetrics("GedeOke", 2, 5, 2021, (("C#", 1), ("HTML & CSS", 1)))
        svg = render_pulse_svg(special, "light")
        ET.fromstring(svg)
        self.assertIn("HTML &amp; CSS", svg)

    def test_write_pulse_assets_creates_both_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dark_path, light_path = write_pulse_assets(self.sample, Path(tmp))
            self.assertTrue(dark_path.exists())
            self.assertTrue(light_path.exists())
            ET.fromstring(dark_path.read_text(encoding="utf-8"))
            ET.fromstring(light_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
