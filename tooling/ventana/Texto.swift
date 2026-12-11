import Foundation
import PDFKit

/// `busqueda --texto entrada.pdf salida.txt`: the text of a PDF with the reader of the Mac, no window.
/// Hunter calls it only when `pdftotext` is not installed (tooling/bank.py).
/// Exit 0 with the text written; 1 when the file is not a readable PDF or has no text layer.
func extraerTexto(entrada: URL, salida: URL) -> Int32 {
    guard let documento = PDFDocument(url: entrada), !documento.isLocked else { return 1 }
    var paginas: [String] = []
    for i in 0..<documento.pageCount {
        paginas.append(documento.page(at: i)?.string ?? "")
    }
    let texto = paginas.joined(separator: "\n\u{0C}")
    guard texto.trimmingCharacters(in: .whitespacesAndNewlines).count > 0 else { return 1 }
    do { try texto.write(to: salida, atomically: true, encoding: .utf8) } catch { return 1 }
    return 0
}
