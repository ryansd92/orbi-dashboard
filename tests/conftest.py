import socket
import pytest
from orbi.store import Store
from orbi.log_crypto import LogCipher

@pytest.fixture(autouse=True)
def no_live_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError('Tests must not contact the network or live router')
    monkeypatch.setattr(socket.socket, 'connect', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)
    monkeypatch.setattr('orbi.internet.ping', blocked)

@pytest.fixture
def store(tmp_path):
    value = Store(tmp_path / 'test.sqlite3', log_cipher=LogCipher(lambda: b'fixture-only-log-key-32-bytes!!!!!'[:32]))
    yield value
    value.close()
