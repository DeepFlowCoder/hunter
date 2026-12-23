import Foundation
import CryptoKit

/// `busqueda --cifrar` and `busqueda --descifrar`: AES-GCM for the one place Hunter keeps a mail body (tooling/ofertas.py).
/// stdin is the key as 64 hex characters, a newline, then the bytes; stdout is the result. The key never rides an
/// argument list, and a sealed box that does not authenticate (wrong key, edited file) writes nothing and exits 1.
/// Pure on purpose: tests/test_ofertas.py compiles this file alone on a Mac.
enum Cifrado {
    static func clave(hex: String) -> SymmetricKey? {
        let h = Array(hex.utf8)
        guard h.count == 64 else { return nil }
        var bytes = [UInt8]()
        for i in stride(from: 0, to: 64, by: 2) {
            guard let byte = UInt8(String(decoding: h[i..<i + 2], as: UTF8.self), radix: 16) else { return nil }
            bytes.append(byte)
        }
        return SymmetricKey(data: Data(bytes))
    }

    static func cifrar(_ datos: Data, con clave: SymmetricKey) -> Data? {
        try? AES.GCM.seal(datos, using: clave).combined
    }

    static func descifrar(_ datos: Data, con clave: SymmetricKey) -> Data? {
        guard let caja = try? AES.GCM.SealedBox(combined: datos) else { return nil }
        return try? AES.GCM.open(caja, using: clave)
    }

    static func ejecutar(descifrando: Bool) -> Int32 {
        let todo = FileHandle.standardInput.readDataToEndOfFile()
        guard let corte = todo.firstIndex(of: 10),
              let hex = String(data: todo[todo.startIndex..<corte], encoding: .utf8),
              let clave = clave(hex: hex) else { return 2 }
        let resto = Data(todo[todo.index(after: corte)...])
        guard let salida = descifrando ? descifrar(resto, con: clave) : cifrar(resto, con: clave) else { return 1 }
        FileHandle.standardOutput.write(salida)
        return 0
    }
}
