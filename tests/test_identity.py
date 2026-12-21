"""Chuẩn hóa định danh đầu vào cho khóa giả danh tác giả đang sử dụng."""
import unittest

from fb_scraper.common.identity import normalized_author

FB = "https://www.facebook.com/"


class NormalizedAuthorTests(unittest.TestCase):
    def test_tracking_parameters_are_dropped(self):
        first = normalized_author(FB + "hainamleadinvest?__cft__[0]=AZj&__tn__=-]C%2CP-R")
        second = normalized_author(FB + "hainamleadinvest/?__cft__[0]=XYZ")
        self.assertEqual(first, "fb-user:hainamleadinvest")
        self.assertEqual(first, second)

    def test_profile_and_group_member_links_share_one_key(self):
        expected = "fb:100077296412056"
        self.assertEqual(normalized_author(FB + "profile.php?id=100077296412056&__cft__[0]=A"), expected)
        self.assertEqual(normalized_author(FB + "groups/1110187625238585/user/100077296412056/"), expected)
        self.assertEqual(normalized_author(FB + "people/Ten-Nguoi/100077296412056/"), expected)

    def test_fallback_to_name_and_skip_anonymous(self):
        self.assertEqual(normalized_author("", "Tuyển Dụng Online"), "name:tuyển dụng online")
        self.assertIsNone(normalized_author(FB + "groups/151080472178386/", "Người tham gia ẩn danh"))
        self.assertIsNone(normalized_author(FB + "groups/151080472178386/", ""))


if __name__ == "__main__":
    unittest.main()
