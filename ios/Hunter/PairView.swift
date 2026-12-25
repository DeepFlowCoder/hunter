import HunterCore
import SwiftUI

struct PairView: View {
    enum Mode: Hashable { case scan, code }

    let model: AppModel
    let message: String?
    @State private var mode: Mode = TestMode.on ? .code : .scan
    @State private var host = ""
    @State private var typedCode = ""
    @State private var problem: String?
    @State private var busy = false
    /// A pairing to a name outside `*.ts.net`, waiting for the person's yes before anything is sent.
    @State private var unconfirmed: PairingInput?

    var body: some View {
        FittedScroll(alignment: .top) { form }
            .alert(unconfirmed.map { Copy.pairConfirmTitle(Self.host(of: $0)) } ?? "",
                   isPresented: Binding(get: { unconfirmed != nil }, set: { if !$0 { unconfirmed = nil } }),
                   presenting: unconfirmed) { input in
                Button(Copy.pairConfirmButton) { send(input) }.accessibilityIdentifier("pair-confirm")
                Button(Copy.cancel, role: .cancel) {}
            } message: { _ in
                Text(Copy.pairConfirmMessage)
            }
    }

    private var form: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(Copy.pairTitle).font(Typeface.ui(24, .medium, relativeTo: .title2)).foregroundStyle(Palette.fg)
            Text(Copy.pairHelp).font(Typeface.ui(15)).foregroundStyle(Palette.muted)
            Picker("", selection: $mode) {
                Text(Copy.scanTab).tag(Mode.scan)
                Text(Copy.codeTab).tag(Mode.code)
            }
            .pickerStyle(.segmented)
            .accessibilityIdentifier("pair-mode")
            if let shown = problem ?? message {
                Text(shown).font(Typeface.ui(14)).foregroundStyle(Palette.errInk).accessibilityIdentifier("pair-problem")
            }
            switch mode {
            case .scan:
                QRScannerView(onCode: scanned, onDenied: { problem = Copy.cameraDenied })
                    .clipShape(RoundedRectangle(cornerRadius: 12))
                    .frame(height: 320)
            case .code:
                VStack(alignment: .leading, spacing: 8) {
                    Text(Copy.hostLabel).font(Typeface.ui(13)).foregroundStyle(Palette.muted)
                    TextField(Copy.hostPlaceholder, text: $host)
                        .textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                        .textFieldStyle(.roundedBorder).accessibilityIdentifier("host-field")
                    Text(Copy.codeLabel).font(Typeface.ui(13)).foregroundStyle(Palette.muted)
                    TextField("1234 5678", text: $typedCode)
                        .keyboardType(.numberPad).textFieldStyle(.roundedBorder)
                        .accessibilityIdentifier("code-field")
                    Button(Copy.pairButton, action: submitCode)
                        .buttonStyle(.hunterFilled).disabled(busy)
                        .accessibilityIdentifier("pair-button")
                }
            }
        }
        .padding(24)
    }

    private static func host(of input: PairingInput) -> String {
        switch input {
        case .qr(let host, _), .code(let host, _): return host
        }
    }

    private func scanned(_ payload: String) {
        guard !busy else { return }
        do {
            run(try Pairing.parseQR(payload))
        } catch {
            problem = Copy.notHunterCode
        }
    }

    private func submitCode() {
        do {
            run(try Pairing.code(host: host, typed: typedCode))
        } catch PairingError.invalidHost {
            problem = Copy.invalidHost
        } catch {
            problem = Copy.invalidCode
        }
    }

    private func run(_ input: PairingInput) {
        guard !Pairing.needsConfirmation(input) else { return unconfirmed = input }
        send(input)
    }

    private func send(_ input: PairingInput) {
        unconfirmed = nil
        busy = true
        problem = nil
        Task {
            await model.pair(input)
            busy = false
        }
    }
}
