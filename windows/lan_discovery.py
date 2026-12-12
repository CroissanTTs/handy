"""Small local broadcast responder. Discovery never carries credentials or grants access."""
import socket
import threading

PORT = 47994
QUERY = b'LANREMOTE/1 DISCOVER\x00'
RESPONSE = b'LANREMOTE/1 FOUND\x00'
NONCE_BYTES = 16


class LanDiscoveryResponder:
    def __init__(self, host='0.0.0.0', port=PORT):
        self.host, self.port = host, port
        self._socket = None
        self._thread = None
        self._stop = threading.Event()

    def start(self):
        if self._thread is not None:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((self.host, self.port))
            sock.settimeout(.2)
            self.port = sock.getsockname()[1]
            self._socket = sock
            self._stop.clear()
            self._thread = threading.Thread(target=self._serve, args=(sock,), daemon=True,
                                            name='LAN Remote discovery')
            self._thread.start()
        except BaseException:
            sock.close()
            self._thread = self._socket = None
            raise

    def _serve(self, sock):
        length = len(QUERY) + NONCE_BYTES
        while not self._stop.is_set():
            try:
                # One extra byte detects oversize packets on platforms that truncate recvfrom().
                packet, peer = sock.recvfrom(length + 1)
                if len(packet) == length and packet.startswith(QUERY):
                    sock.sendto(RESPONSE + packet[len(QUERY):], peer)
            except (socket.timeout, OSError):
                # Windows can report WSAEMSGSIZE or an ICMP reply on a UDP socket.
                if sock.fileno() < 0:
                    return

    def stop(self):
        self._stop.set()
        if self._socket is not None:
            self._socket.close()
            self._socket = None
        if self._thread is not None:
            self._thread.join(.5)
            self._thread = None
