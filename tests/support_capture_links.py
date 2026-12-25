"""Helpers and fixtures of test_capture_links.py that other test files share; imported from here, never from the test file."""


def redirecting(routes, requests):
    """A recorded transport: url -> (status, headers, body); every (url, address) pair is logged."""
    def request(url, timeout, addresses):
        requests.append((url, addresses))
        return routes[url]
    return request


A, B = "93.184.216.34", "93.184.216.35"
