from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.urls import Resolver404, resolve, reverse

from .registration_test_helpers import verify_signup


class PublicSurfaceTests(TestCase):
    """
    Test the public deployment URL surface and readiness endpoint
    """

    def test_legacy_public_mutation_routes_are_closed(self):
        """
        Legacy public mutation and generated API routes are not exposed
        """
        legacy_routes = (
            "/api/",
            "/api/product/",
            "/dynamic-dt/",
            "/create/product/",
            "/update/product/1/",
            "/delete/product/1/",
            "/export-csv/product/",
            "/login/jwt/",
        )

        for route in legacy_routes:
            with self.subTest(route=route):
                with self.assertRaises(Resolver404):
                    resolve(route)

                response = self.client.get(route)

                self.assertEqual(response.status_code, 404)

    def test_password_reset_route_family_is_available(self):
        """
        Recovery pages are reachable and invalid tokens show a usable error page
        """
        reset_routes = (
            "/accounts/password-reset/",
            "/accounts/password-reset-done/",
            "/accounts/password-reset-confirm/NA/token-value/",
            "/accounts/password-reset-complete/",
        )

        for route in reset_routes:
            with self.subTest(route=route):
                response = self.client.get(route)

                self.assertEqual(response.status_code, 200)

    def test_login_and_registration_routes_remain_reachable(self):
        """
        Closing reset routes leaves ordinary account entry points available
        """
        account_routes = (
            "/login/",
            "/register/",
            "/accounts/login/",
            "/accounts/register/",
        )

        for route in account_routes:
            with self.subTest(route=route):
                response = self.client.get(route)

                self.assertEqual(response.status_code, 200)

    @override_settings(ORCID_CLIENT_ID="")
    def test_orcid_login_failures_are_visible_once_without_echoing_callback_values(self):
        for url, text in (
            (reverse("orcid_login"), "ORCID sign in is not configured"),
            (reverse("orcid_callback") + "?code=private-callback", "ORCID sign in could not be verified"),
        ):
            page = self.client.get(url, follow=True)
            self.assertContains(page, text)
            self.assertNotContains(page, "private-callback")
            self.assertNotContains(self.client.get(reverse("login")), text)

    def test_registration_help_is_rendered_and_linked_to_inputs(self):
        """
        Show registration guidance and associate it with its input

        Both hints use the same plain text style and remain available to
        assistive technology when the registration page is rendered.
        """
        verify_signup(self, self.client)
        response = self.client.get(reverse("register"))
        form = response.context["form"]

        for field_name in ("username", "password1"):
            with self.subTest(field=field_name):
                field = form[field_name]
                help_id = f"{field.auto_id}_helptext"

                self.assertTrue(field.help_text)
                self.assertContains(response, f'id="{help_id}"')
                self.assertContains(response, f'aria-describedby="{help_id}"')
                self.assertContains(response, field.help_text)
                self.assertContains(
                    response,
                    f'<small id="{help_id}" class="d-block mt-1 text-muted">'
                    f"{field.help_text}</small>",
                    html=True,
                )

        self.assertNotContains(response, 'class="mt-2 p-2 border rounded bg-light"')

    def test_healthz_returns_ok_when_database_is_ready(self):
        """
        Health endpoint returns ok after a live database query succeeds
        """
        response = self.client.get(reverse("healthz"))

        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(response.content, {"status": "ok"})

    def test_healthz_returns_unavailable_when_database_query_fails(self):
        """
        Health endpoint returns unavailable when the database query fails
        """
        with patch(
            "apps.pages.views.connection.cursor",
            side_effect=DatabaseError("database unavailable"),
        ):
            response = self.client.get(reverse("healthz"))

        self.assertEqual(response.status_code, 503)
        self.assertJSONEqual(response.content, {"status": "unavailable"})
