import HunterCore
import Observation
import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// «Mandar a Hunter» in the share sheet of Safari, the LinkedIn app or any other. It sends the page's address and
/// shared text to the paired Mac with the extensions credential and shows the Mac's own sentence. It has no
/// access to the device credential: that item belongs to the app alone and sits behind Face ID.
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
        case done(ShareOutcome)
    }

    var state = State.sending

    func send(providers: [NSItemProvider]) async {
        state = .done(await outcome(providers))
    }

    private func outcome(_ providers: [NSItemProvider]) async -> ShareOutcome {
        let item = await Self.read(providers)
        guard !item.isEmpty else { return .nothingToSend }
        let paired = PairedMac.paired()
        guard let endpoint = paired?.endpoint, let credential = paired?.credential else { return .notPaired }
        do {
            let request = try ShareRequest.make(endpoint: endpoint, credential: credential, item: item)
            let (data, response) = try await URLSession(configuration: .ephemeral).data(for: request)
            return ShareOutcome.interpret(status: (response as? HTTPURLResponse)?.statusCode ?? 0, data: data)
        } catch {
            return ShareOutcome.interpret(error)
        }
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

    var body: some View {
        VStack(spacing: 16) {
            Text("Mandar a Hunter").font(.headline).accessibilityIdentifier("share-title")
            switch model.state {
            case .sending:
                ProgressView()
                Text("Mandando a Hunter…").accessibilityIdentifier("share-sending")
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
