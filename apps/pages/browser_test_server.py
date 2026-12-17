"""Serve concurrent browser connections while keeping shared SQLite access serial"""

from threading import Lock

from django.core.servers.basehttp import ThreadedWSGIServer
from django.test.testcases import LiveServerThread


class BrowserTestServer(ThreadedWSGIServer):
    """Allow browser preconnections without sharing SQLite cursors across requests"""

    def set_app(self, application):
        if not self.connections_override:
            return super().set_app(application)
        lock = Lock()

        def serialize(environ, start_response):
            # Acquire only after HTTP headers arrive. Include lazy iterators and
            # request cleanup in the same critical section for in memory SQLite.
            with lock:
                response = application(environ, start_response)
                try:
                    yield from response
                finally:
                    if hasattr(response, "close"):
                        response.close()

        return super().set_app(serialize)


class BrowserServerThread(LiveServerThread):
    server_class = BrowserTestServer
