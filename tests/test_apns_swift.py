"""The window program's APNs signing and request reading, compiled alone on a Mac (ios.yml runs it on the xcode-27 runner).

Intent: the iPhone notice's requirements say the window program signs the ES256 token against the person's .p8 key; the key here
is made by the test, never a real one. Skipped where there is no macOS and swiftc, like tests/test_ofertas.py.
"""
import os
import shutil
import subprocess
import sys

import pytest

VENTANA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tooling", "ventana")

pytestmark = pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc")),
                                reason="needs macOS and swiftc")

DRIVER = r'''
import Foundation
import CryptoKit

func decode(_ text: Substring) -> Data {
    var s = String(text).replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
    while s.count % 4 != 0 { s += "=" }
    return Data(base64Encoded: s)!
}
let key = P256.Signing.PrivateKey()
let pem = key.pemRepresentation
guard let loaded = ApnsFirma.clave(pem: pem) else { print("NOKEY"); exit(1) }
let when = Date(timeIntervalSince1970: 1_800_000_000)
let jwt = ApnsFirma.token(claveId: "ABC123DEFG", equipo: "TEAM123456", emitido: when, clave: loaded)!
let parts = jwt.split(separator: ".")
let header = try! JSONSerialization.jsonObject(with: decode(parts[0])) as! [String: Any]
let claims = try! JSONSerialization.jsonObject(with: decode(parts[1])) as! [String: Any]
let raw = decode(parts[2])
let signature = try! P256.Signing.ECDSASignature(rawRepresentation: raw)
let signed = Data((String(parts[0]) + "." + String(parts[1])).utf8)
print("parts", parts.count)
print("alg", header["alg"] as! String, "kid", header["kid"] as! String)
print("iss", claims["iss"] as! String, "iat", claims["iat"] as! Int)
print("rawbytes", raw.count)
print("verifies", key.publicKey.isValidSignature(signature, for: signed))
print("wrongkey", P256.Signing.PrivateKey().publicKey.isValidSignature(signature, for: signed))
print("pemrefused", ApnsFirma.clave(pem: "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n") == nil)
let token = String(repeating: "ab", count: 32)
func request(_ host: String, _ id: String = "ABC123DEFG", _ tokens: [String] = [token]) -> ApnsPedido? {
    let body: [String: Any] = ["host": host, "topic": "io.github.deepflowcoder.hunter", "service": "s", "account": "p8",
                               "key_id": id, "team_id": "TEAM123456", "tokens": tokens,
                               "payload": ["aps": ["alert": ["title": "Hunter", "body": "x"], "mutable-content": 1]]]
    return ApnsPedido.leer(try! JSONSerialization.data(withJSONObject: body))
}
print("apple", request("api.push.apple.com") != nil)
print("sandbox", request("api.sandbox.push.apple.com") == nil)
print("other", request("evil.example") == nil)
print("badid", request("api.push.apple.com", "short") == nil)
print("badtoken", request("api.push.apple.com", "ABC123DEFG", ["../../x"]) == nil)
print("url", request("api.push.apple.com")!.direccion(token)!.absoluteString)
'''


def test_the_token_verifies_against_the_key_and_the_request_names_only_apple(tmp_path):
    (tmp_path / "main.swift").write_text(DRIVER)
    binary = tmp_path / "apns-driver"
    built = subprocess.run(["swiftc", "-swift-version", "5", os.path.join(VENTANA, "ApnsFirma.swift"),
                            os.path.join(VENTANA, "ApnsPedido.swift"), str(tmp_path / "main.swift"), "-o", str(binary)],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    out = subprocess.run([str(binary)], capture_output=True, text=True, check=True).stdout.splitlines()
    assert out == ["parts 3", "alg ES256 kid ABC123DEFG", "iss TEAM123456 iat 1800000000", "rawbytes 64",
                   "verifies true", "wrongkey false", "pemrefused true", "apple true", "sandbox true", "other true",
                   "badid true", "badtoken true", f"url https://api.push.apple.com/3/device/{'ab' * 32}"]
