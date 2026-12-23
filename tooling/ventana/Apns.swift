import Foundation

/// `busqueda --apns`: reads the request on stdin, signs the provider token with the key kept in the login Keychain
/// and sends the fixed push to each device token over HTTP/2 (URLSession negotiates it with api.push.apple.com).
/// stdout gets one JSON line per token: {"token", "status", "reason"}; status 0 means the request never got an answer.
/// Windowless like --aviso and --cifrar. Exit 0 when it answered every token, 1 when it could not start, 2 for a
/// request it refuses.
enum Apns {
    /// Sin redirecciones: Apple's answer is the only one read, and the token never follows a redirect.
    final class SinRedireccion: NSObject, URLSessionTaskDelegate {
        func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                        newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
            completionHandler(nil)
        }
    }

    /// The .p8 as the Keychain holds it (base64 of the PEM), read through the system `security` tool: the item was
    /// made by it, so no extra Keychain prompt waits at 6:30 for someone to answer.
    static func leerLlave(servicio: String, cuenta: String) -> String? {
        let proceso = Process()
        proceso.executableURL = URL(fileURLWithPath: "/usr/bin/security")
        proceso.arguments = ["find-generic-password", "-s", servicio, "-a", cuenta, "-w"]
        let salida = Pipe()
        proceso.standardOutput = salida
        proceso.standardError = FileHandle.nullDevice
        guard (try? proceso.run()) != nil else { return nil }
        let limite = DispatchTime.now() + 15
        DispatchQueue.global().asyncAfter(deadline: limite) { if proceso.isRunning { proceso.terminate() } }
        let datos = salida.fileHandleForReading.readDataToEndOfFile()
        proceso.waitUntilExit()
        guard proceso.terminationStatus == 0,
              let base64 = String(data: datos, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines),
              let pem = Data(base64Encoded: base64) else { return nil }
        return String(data: pem, encoding: .utf8)
    }

    static func ejecutar() -> Int32 {
        guard let pedido = ApnsPedido.leer(FileHandle.standardInput.readDataToEndOfFile()) else { return 2 }
        guard let pem = leerLlave(servicio: pedido.servicio, cuenta: pedido.cuenta),
              let llave = ApnsFirma.clave(pem: pem),
              let jwt = ApnsFirma.token(claveId: pedido.claveId, equipo: pedido.equipo, emitido: Date(), clave: llave)
        else { return 1 }
        let sesion = URLSession(configuration: .ephemeral, delegate: SinRedireccion(), delegateQueue: nil)
        defer { sesion.finishTasksAndInvalidate() }
        for token in pedido.tokens {
            guard let url = pedido.direccion(token) else { return 2 }
            var peticion = URLRequest(url: url, timeoutInterval: 20)
            peticion.httpMethod = "POST"
            peticion.httpBody = pedido.carga
            peticion.setValue("bearer \(jwt)", forHTTPHeaderField: "authorization")
            peticion.setValue(ApnsPedido.tema, forHTTPHeaderField: "apns-topic")
            peticion.setValue("alert", forHTTPHeaderField: "apns-push-type")
            peticion.setValue("10", forHTTPHeaderField: "apns-priority")
            let espera = DispatchSemaphore(value: 0)
            var estado = 0
            var motivo = ""
            sesion.dataTask(with: peticion) { datos, respuesta, _ in
                estado = (respuesta as? HTTPURLResponse)?.statusCode ?? 0
                if let datos, let json = try? JSONSerialization.jsonObject(with: datos) as? [String: Any] {
                    motivo = json["reason"] as? String ?? ""
                }
                espera.signal()
            }.resume()
            _ = espera.wait(timeout: .now() + 25)
            let linea: [String: Any] = ["token": token, "status": estado, "reason": motivo]
            if let bytes = try? JSONSerialization.data(withJSONObject: linea, options: [.sortedKeys]) {
                FileHandle.standardOutput.write(bytes + Data("\n".utf8))
            }
        }
        return 0
    }
}
