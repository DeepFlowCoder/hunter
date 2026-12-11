import AppKit
import WebKit

/// `busqueda --pdf entrada.html salida.pdf`: prints one HTML file with the WebKit of the Mac.
/// Hunter calls it only when Google Chrome is not installed (tooling/documents.py).
final class Impresora: NSObject, WKNavigationDelegate {
    let entrada: URL
    let salida: URL
    /// Vertical and horizontal margins in mm, then optionally the page height in mm, as the CV
    /// stylesheet asks (documents.CV_MARGINS); empty means Letter with documents._PDF_CSS's margins.
    let medidas: [Double]
    var alto: CGFloat { medidas.count == 3 ? CGFloat(medidas[2] / 25.4 * 72) : 792 }
    let web: WKWebView
    // A WKWebView only paginates for print while it lives in a window.
    let ventana = NSWindow(contentRect: NSRect(x: -4000, y: -4000, width: 612, height: 792),
                           styleMask: [.borderless], backing: .buffered, defer: false)

    init(entrada: URL, salida: URL, medidas: [Double] = []) {
        self.entrada = entrada
        self.salida = salida
        self.medidas = medidas.count >= 2 ? medidas : []
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 612, height: 792))
        super.init()
        web.navigationDelegate = self
        ventana.isReleasedWhenClosed = false
        ventana.contentView = web
    }

    func empezar() {
        ventana.orderBack(nil)
        web.loadFileURL(entrada, allowingReadAccessTo: entrada.deletingLastPathComponent())
        // Nothing else ends the process if the page never finishes loading.
        DispatchQueue.main.asyncAfter(deadline: .now() + 90) { exit(1) }
    }

    func webView(_ w: WKWebView, didFinish n: WKNavigation!) {
        // @page in the document says Letter with 16 mm x 17 mm margins (documents._PDF_CSS) unless
        // the arguments say otherwise; the print info has to agree because WebKit lays pages out from it.
        let info = NSPrintInfo()
        info.paperSize = NSSize(width: 612, height: alto)
        info.topMargin = (medidas.first ?? 16) / 25.4 * 72
        info.bottomMargin = info.topMargin
        info.leftMargin = (medidas.count > 1 ? medidas[1] : 17) / 25.4 * 72
        info.rightMargin = info.leftMargin
        info.jobDisposition = .save
        info.dictionary()[NSPrintInfo.AttributeKey.jobSavingURL] = salida
        let op = w.printOperation(with: info)
        op.showsPrintPanel = false
        op.showsProgressPanel = false
        op.view?.frame = NSRect(x: 0, y: 0, width: 612, height: alto)
        op.runModal(for: ventana, delegate: self, didRun: #selector(termino(_:success:contextInfo:)), contextInfo: nil)
    }

    func webView(_ w: WKWebView, didFail n: WKNavigation!, withError e: Error) { exit(1) }
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) { exit(1) }

    @objc func termino(_ op: NSPrintOperation, success: Bool, contextInfo: UnsafeMutableRawPointer?) {
        exit(success ? 0 : 1)
    }
}
