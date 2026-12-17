"""HTTP servers that listen on 127.0.0.1 without asking the resolver for this Mac's name."""
import http.server
import socketserver


class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):
        # http.server's own server_bind sets server_name from socket.getfqdn, a reverse name lookup. On a hosted macOS
        # runner the first one in a process stalls about 35 s, so whatever binds first waits that long before it
        # listens. Nothing in Hunter reads server_name.
        socketserver.TCPServer.server_bind(self)
        host, self.server_port = self.server_address[:2]
        self.server_name = str(host)
