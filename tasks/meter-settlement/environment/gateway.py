"""Client for the local settlement service."""
import http.client
import json
import socket


def put(endpoint, key, changes):
    conn = http.client.HTTPConnection('localhost',timeout=6)
    if endpoint.startswith('tcp:'):
        conn.sock = socket.create_connection(('127.0.0.1', int(endpoint[4:])),6)
    else:
        conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.sock.settimeout(6)
        conn.sock.connect(endpoint)
    try:
        conn.request('PUT','/settlements/'+key, json.dumps(changes).encode(),
                     {'Content-Type':'application/json'})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()
