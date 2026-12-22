"""The app server comes back on its usual port after a quick restart, and still moves on when another program holds it."""

import socket
import threading

from llm_hub.web.launch import is_free


def _listener():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    return sock, sock.getsockname()[1]


def test_a_port_just_released_after_a_connection_counts_as_free():
    server, port = _listener()
    client = socket.create_connection(("127.0.0.1", port))
    conn, _ = server.accept()
    conn.close()  # the server closes first, so its side of the connection sits in TIME_WAIT
    client.close()
    server.close()
    assert is_free(port)


def test_a_port_with_a_live_listener_is_taken():
    server, port = _listener()
    try:
        assert not is_free(port)
    finally:
        server.close()


def test_a_program_listening_on_all_addresses_holds_the_port():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("0.0.0.0", 0))
    server.listen()
    port = server.getsockname()[1]
    def accept_once():
        try:
            server.accept()[0].close()
        except OSError:  # closed below
            pass
    accepting = threading.Thread(target=accept_once, daemon=True)
    accepting.start()
    try:
        assert not is_free(port)
    finally:
        server.close()
