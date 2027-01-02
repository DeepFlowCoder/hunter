import HunterCore
import Observation
import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// «Mandar a Hunter» in the share sheet of Safari, the LinkedIn app or any other. It sends the page's address and
/// shared text to the paired Mac, signed with the extensions key once the Mac proved it holds it, and shows the Mac's
/// own sentence. It has no access to the app key: that item belongs to the app alone and sits behind Face ID.
final class ShareViewController: UIViewController {
    private let model = ShareModel()

    override func viewDidLoad() {
        super.viewDidLoad()
        let host = UIHostingController(rootView: ShareView(model: model) { [weak self] in
            self?.extensionContext?.completeRequest(returningItems: nil)
        })
        addChild(host)
        host.view.frame = view.bounds
        host.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(host.view)
        host.didMove(toParent: self)
        let providers = (extensionContext?.inputItems as? [NSExtensionItem] ?? []).flatMap { $0.attachments ?? [] }
        Task { await model.send(providers: providers) }
    }
}

@MainActor
@Observable
final class ShareModel {
    enum State: Equatable {
        case sending
        case asking(RoleAsk)
        case done(ShareOutcome)
    }

    var state = State.sending
    private var item = SharedItem(url: nil, text: nil)

    func send(providers: [NSItemProvider]) async {
        item = await Self.read(providers)
        await deliver(role: nil)
    }

    /// «Guardar» on the two fields: the same share again, now with the Puesto and Empresa the person confirmed.
    func confirm(_ role: RoleAsk) async {
        state = .sending
        await deliver(role: role)
    }

    private func deliver(role: RoleAsk?) async {
        guard !item.isEmpty else { return state = .done(.nothingToSend) }
        guard let paired = PairedMac.paired() else { return state = .done(.notPaired) }
        let outcome = await ShareRequest.send(item, role: role, endpoint: paired.endpoint, key: paired.key)
        if let ask = outcome.ask { state = .asking(ask) } else { state = .done(outcome) }
    }

    private static func read(_ providers: [NSItemProvider]) async -> SharedItem {
        var urls: [URL] = []
        var texts: [String] = []
        for provider in providers {
            if provider.hasItemConformingToTypeIdentifier(UTType.url.identifier),
               let value = try? await provider.loadItem(forTypeIdentifier: UTType.url.identifier) {
                if let url = value as? URL { urls.append(url) } else if let text = value as? String, let url = URL(string: text) { urls.append(url) }
            } else if provider.hasItemConformingToTypeIdentifier(UTType.plainText.identifier),
                      let value = try? await provider.loadItem(forTypeIdentifier: UTType.plainText.identifier),
                      let text = value as? String {
                texts.append(text)
            }
        }
        return SharedItem.choose(urls: urls, texts: texts)
    }
}

struct ShareView: View {
    let model: ShareModel
    let finish: () -> Void
    @State private var role = RoleAsk(puesto: "", empresa: "")

    var body: some View {
        VStack(spacing: 16) {
            Text("Mandar a Hunter").font(.headline).accessibilityIdentifier("share-title")
            switch model.state {
            case .sending:
                ProgressView()
                Text("Mandando a Hunter…").accessibilityIdentifier("share-sending")
            case .asking(let ask):
                Text("Confirma el puesto y la empresa para guardarla.")
                    .multilineTextAlignment(.center)
                    .accessibilityIdentifier("share-ask")
                TextField("Puesto", text: $role.puesto)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("share-puesto")
                TextField("Empresa", text: $role.empresa)
                    .textFieldStyle(.roundedBorder)
                    .accessibilityIdentifier("share-empresa")
                Button("Guardar") { Task { await model.confirm(role) } }
                    .buttonStyle(.borderedProminent)
                    .disabled(!role.isComplete)
                    .accessibilityIdentifier("share-save")
                Button("Cancelar", action: finish)
                    .accessibilityIdentifier("share-cancel")
                    .onAppear { role = ask }
            case .done(let outcome):
                Image(systemName: outcome.saved ? "checkmark.circle.fill" : "exclamationmark.circle")
                    .font(.largeTitle)
                    .foregroundStyle(outcome.saved ? .green : .orange)
                Text(outcome.sentence)
                    .multilineTextAlignment(.center)
                    .accessibilityIdentifier("share-message")
                Button("Listo", action: finish)
                    .buttonStyle(.borderedProminent)
                    .accessibilityIdentifier("share-done")
            }
        }
        .padding(24)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(.background)
    }
}
