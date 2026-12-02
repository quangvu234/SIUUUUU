"""Các ca hồi quy cho lương thông thường, bài mồi, khử trùng và ngữ cảnh nhiều nguồn."""
import unittest

from fb_scraper.analysis.default_rules import DEFAULT_SETTINGS, RULES
from fb_scraper.analysis.features import extract
from fb_scraper.analysis.rules import build_segments, compile_rule
from fb_scraper.analysis.scoring import assess
from tests.test_analysis_rules import score


BAIT = "Tuyển CTV làm nhiệm vụ online, thu nhập hấp dẫn, không cọc, ib Zalo 0912345678"
PAYMENT = "Nạp tiền để làm nhiệm vụ nhận hoa hồng. Liên hệ Zalo 0912345678."


class ScoringRefinementTests(unittest.TestCase):
    def test_regular_monthly_salary_does_not_trigger_income_rule(self):
        for job, salary in (("NVKD", 15), ("kế toán", 30), ("kỹ thuật", 50)):
            with self.subTest(job=job):
                result = score(f"Tuyển {job} lương {salary} triệu/tháng. Liên hệ Zalo 0912345678")
                self.assertNotIn("J01B", result["matched_rules"])
                self.assertEqual(result["risk_level"], "LOW")

    def test_income_rule_requires_low_barrier_context(self):
        result = score("Tuyển CTV làm tại nhà thu nhập 900k/ngày")
        self.assertIn("J01B", result["matched_rules"])
        match = next(item for item in result["matches"] if item["rule_id"] == "J01B")
        self.assertEqual(match["points"], 14)

    def test_no_deposit_baits_are_medium_without_inventing_payment(self):
        for text, expected in ((BAIT, 39), (BAIT.replace("thu nhập hấp dẫn", "thu nhập 900k/ngày"), 41)):
            result = score(text)
            self.assertEqual((result["risk_score"], result["risk_level"]), (expected, "MEDIUM"))
            self.assertIn("X02", result["matched_rules"])
            self.assertFalse(any(item["counted"] and item["group"] == "payment_request" for item in result["matches"]))

    def test_all_payment_rules_share_one_counted_core(self):
        result = score("Tuyển cộng tác viên làm nhiệm vụ online. Nạp tiền để nhận hoa hồng. Liên hệ Zalo 0912345678.")
        payment = [item for item in result["matches"] if item["group"] == "payment_request" and item["counted"]]
        self.assertEqual(len(payment), 1)
        self.assertEqual(payment[0]["points"], 28)
        self.assertEqual(result["risk_score"], 65)
        self.assertTrue(any(item["rule_id"] == "J06" and not item["counted"] for item in result["matches"]))

    def test_payment_repetition_and_lure_combos_are_not_stacked(self):
        text = BAIT + ". " + PAYMENT
        first, repeated = score(text), score(text + "\n" + PAYMENT * 3)
        self.assertEqual(first["risk_score"], repeated["risk_score"])
        combos = [item for item in first["matches"] if item["group"] == "combo_lure" and item["counted"]]
        self.assertEqual([(item["rule_id"], item["points"]) for item in combos], [("X01", 25)])

    def test_caption_and_ocr_can_supply_different_combo_conditions(self):
        result = score("Cần tuyển 5 bạn làm online, ib gấp", ["Nạp 200k nhận hoa hồng 500k/ngày"])
        combo = next(item for item in result["matches"] if item["rule_id"] == "X01")
        self.assertTrue(combo["counted"])
        self.assertTrue({"post", "ocr"} <= {item["source"] for item in combo["evidence"]})
        self.assertGreaterEqual(result["risk_score"], 25)

    def test_ocr_images_are_separate_windows_but_combos_span_them(self):
        result = score("", ["Tuyển CTV làm nhiệm vụ online", "Nạp tiền để nhận hoa hồng"])
        self.assertNotIn("J04", result["matched_rules"])
        self.assertIn("J06", result["matched_rules"])
        self.assertIn("X01", result["matched_rules"])

    def test_job_to_investment_combo_can_link_caption_and_ocr(self):
        result = score("Tuyển cộng tác viên.", ["Sàn USDT lợi nhuận cố định. Nạp vốn đầu tư sinh lời 30% mỗi tháng."])
        combo = next(item for item in result["matches"] if item["rule_id"] == "I07")
        self.assertTrue(combo["counted"])
        self.assertTrue({"post", "ocr"} <= {item["source"] for item in combo["evidence"]})
        self.assertEqual(result["category"], "JOB_TO_INVESTMENT_INDICATORS")

    def test_short_warning_and_pure_warning_with_contact_remain_low(self):
        for text in ("Cảnh báo bọn này lừa đảo nhé, nó bắt chuyển khoản làm nhiệm vụ",
                     "Cảnh báo lừa đảo giả mạo công an qua Zalo 0912345678. Đừng nạp tiền."):
            result = score(text)
            self.assertEqual(result["context"]["type"], "WARNING")
            self.assertLess(result["risk_score"], 25)

    def test_warning_prefix_does_not_discount_hard_self_promotion(self):
        text = ("Cảnh báo mọi người tránh xa mấy bên lừa đảo bắt cọc, bên em uy tín 100% tuyển CTV "
                "làm nhiệm vụ thu nhập hấp dẫn, ib Zalo 0912345678")
        result = score(text)
        self.assertEqual(result["context"]["type"], "PROMOTION")
        self.assertGreater(result["context"]["hard_contact_score"], 0)
        self.assertGreaterEqual(result["risk_score"], 35)
        self.assertTrue(all(item["context_multiplier"] == 1 for item in result["matches"]))

    def test_author_comment_weight_applies_to_rules_and_essential_combo_contributor(self):
        text = "Tuyển CTV làm nhiệm vụ online."
        comments = [{"id": 1, "text": PAYMENT}]
        segments = build_segments(text, [], comments)
        compiled = [compile_rule(rule) for rule in RULES]
        result = assess(segments, extract(text), compiled, DEFAULT_SETTINGS)
        payment = next(item for item in result["matches"] if item["group"] == "payment_request" and item["counted"])
        self.assertEqual(payment["source_multiplier"], .7)
        self.assertEqual(payment["points"], 19.6)
        combo = next(item for item in result["matches"] if item["rule_id"] == "X01")
        self.assertEqual(combo["points"], 17.5)
        self.assertIn("bình luận tác giả", result["explanation"])
        repeated = assess(build_segments(text, [], comments + [{"id": 2, "text": PAYMENT}]), extract(text), compiled, DEFAULT_SETTINGS)
        self.assertEqual(result["risk_score"], repeated["risk_score"])
        disabled = assess(segments, extract(text), compiled, {**DEFAULT_SETTINGS, "author_comment_factor": 0})
        self.assertEqual(disabled["risk_score"], score(text)["risk_score"])

    def test_body_and_comment_rule_keep_only_strongest_source(self):
        text = "Tuyển CTV làm nhiệm vụ online. " + PAYMENT
        result = assess(build_segments(text, [], [{"id": 1, "text": PAYMENT}]), extract(text),
                        [compile_rule(rule) for rule in RULES], DEFAULT_SETTINGS)
        self.assertEqual(result["risk_score"], score(text)["risk_score"])
        self.assertTrue(all(item["source_multiplier"] == 1 for item in result["matches"] if item["counted"]))
