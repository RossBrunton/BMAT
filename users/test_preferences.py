from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse


class PreferenceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="test")
        self.client.force_login(self.user)

    def post(self, view, data):
        return self.client.post(reverse("user:" + view), data, HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def test_only_preferences_opt_in_to_autosave(self):
        response = self.client.get(reverse("user:home"))
        self.assertContains(response, 'class="autosave"', count=2)
        self.assertContains(response, 'role="status"', count=2)

    def test_settings_and_theme_are_independent(self):
        other = User.objects.create_user(username="other")
        result = self.post("home", {"url_settings": "n", "hide_settings": "on", "theme": "grey_boxes"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {"saved": True})
        self.user.settings.refresh_from_db()
        self.assertEqual(self.user.settings.theme, "light")
        result = self.post("theme_change", {"theme": "dark", "url_settings": "v"})
        self.assertEqual(result.json(), {"saved": True})
        self.user.settings.refresh_from_db()
        self.assertEqual(self.user.settings.theme, "dark")
        self.assertEqual(self.user.settings.url_settings, "n")
        self.assertFalse(self.user.settings.no_analytics)
        self.assertTrue(self.user.settings.hide_settings)
        other.settings.refresh_from_db()
        self.assertEqual(other.settings.theme, "light")
        self.assertFalse(other.settings.hide_settings)

    def test_invalid_values_return_errors_without_saving(self):
        for view, field in [("home", "url_settings"), ("theme_change", "theme")]:
            with self.subTest(field=field):
                response = self.post(view, {field: "invalid"})
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
        self.user.settings.refresh_from_db()
        self.assertEqual(self.user.settings.theme, "light")
        self.assertTrue(self.user.settings.no_analytics)

    def test_non_ajax_posts_still_render_the_settings_page(self):
        result = self.client.post(reverse("user:home"), {"url_settings": "n"})
        self.assertContains(result, "Settings Updated Successfully")
        result = self.client.post(reverse("user:theme_change"), {"theme": "dark"})
        self.assertContains(result, "Theme Changed Successfully")
        self.user.settings.refresh_from_db()
        self.assertEqual(self.user.settings.theme, "dark")
        self.assertEqual(self.user.settings.url_settings, "n")

    def test_autosave_requires_login_and_csrf_token(self):
        self.client.logout()
        self.assertEqual(self.post("home", {"url_settings": "n"}).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        response = client.post(reverse("user:home"), {"url_settings": "n"}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.status_code, 403)

    def test_stale_tab_cannot_undo_a_privacy_change(self):
        self.post("home", {"url_settings": "v", "changed": "no_analytics"})
        self.post("home", {"url_settings": "v", "no_analytics": "on", "changed": "no_analytics"})
        # The older tab still has the unchecked box, and only changes the select.
        result = self.post("home", {"url_settings": "y", "changed": "url_settings"})
        self.assertEqual(result.json(), {"saved": True})
        self.user.settings.refresh_from_db()
        self.assertEqual(self.user.settings.url_settings, "y")
        self.assertTrue(self.user.settings.no_analytics)

    def test_changed_fields_must_belong_to_the_form(self):
        response = self.post("home", {"changed": "is_trial", "url_settings": "y"})
        self.assertEqual(response.status_code, 400)
        self.user.settings.refresh_from_db()
        self.assertEqual(self.user.settings.url_settings, "v")
        self.assertFalse(self.user.settings.is_trial)
