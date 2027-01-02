from unittest import TestCase
from unittest.mock import patch

import requests

from peeper.errors import PeeperError
from peeper.handlers.hydro.client import login
from peeper.utils.http import fetch_url


def response(status, location):
    reply = requests.Response()
    reply.status_code = status
    reply.headers["Location"] = location
    reply._content_consumed = True
    return reply


class TestHydroRedirects(TestCase):
    def test_login_never_forwards_secrets_to_another_origin(self):
        for status in (307, 308):
            for destination in ("//other.invalid/", "http://example.org/", "https://example.org:123/"):
                with self.subTest(status=status, destination=destination), patch.object(
                    requests.Session, "send", return_value=response(status, destination)
                ) as send:
                    with self.assertRaises(PeeperError) as error:
                        login("https://example.org/", {"password": "private-value"})
                    self.assertNotIn("private-value", str(error.exception))
                    send.assert_called_once()
                    self.assertFalse(send.call_args.kwargs["allow_redirects"])

    def test_login_follows_same_origin_without_replaying_body_on_302(self):
        with patch.object(
            requests.Session, "send", side_effect=[response(302, "/done"), response(200, "")]
        ) as send:
            login("https://example.org/", {"password": "private-value"}).close()
            request = send.call_args.args[0]
            self.assertEqual(request.url, "https://example.org/done")
            self.assertEqual(request.method, "GET")
            self.assertIsNone(request.body)

    def test_refresh_post_is_not_redirected(self):
        with patch.object(
            requests.Session, "send", return_value=response(307, "https://other.invalid/")
        ) as send:
            with self.assertRaises(PeeperError):
                fetch_url("https://example.org/manage/script", headers={"Cookie": "private-value"})
            send.assert_called_once()
            self.assertFalse(send.call_args.kwargs["allow_redirects"])
