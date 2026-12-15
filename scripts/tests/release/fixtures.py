import urllib.error
from email.message import Message


def http_error(code: int, message: str = "missing") -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://registry", code, message, Message(), None)
