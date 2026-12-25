import SwiftUI

@main
struct HunterApp: App {
    @UIApplicationDelegateAdaptor(PushDelegate.self) private var pushDelegate
    @State private var model = AppModel()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView(model: model)
                .onOpenURL { model.open($0) }
                .task { await model.didBecomeActive() }
                .onChange(of: scenePhase) { _, phase in
                    Task {
                        switch phase {
                        case .background: await model.didEnterBackground()
                        case .active: await model.didBecomeActive()
                        default: break
                        }
                    }
                }
        }
    }
}

struct RootView: View {
    let model: AppModel
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        // iOS snapshots the screen for the app switcher when the app leaves the front: the snapshot must not show
        // a role or a company, however long ago Face ID was passed.
        ZStack {
            content
            if scenePhase != .active { PrivacyCover() }
        }
        .overlay(alignment: .topLeading) {
            if TestMode.on {
                Text("\(model.unlockAsks)").font(.system(size: 1)).opacity(0.01).allowsHitTesting(false)
                    .accessibilityIdentifier("unlock-asks")
            }
        }
    }

    @ViewBuilder
    private var content: some View {
        switch model.phase {
        case .pairing(let message):
            PairView(model: model, message: message)
        case .locked(let message):
            LockView(model: model, message: message)
        case .web:
            if let endpoint = model.endpoint, let session = model.session {
                MainView(model: model, endpoint: endpoint, session: session)
            }
        case .outage:
            OutageView(model: model, kind: .silent)
        case .notYourMac:
            OutageView(model: model, kind: .notYourMac)
        }
    }
}

struct PrivacyCover: View {
    var body: some View {
        ZStack {
            Color(.systemBackground).ignoresSafeArea()
            Image(systemName: "lock.fill").font(.system(size: 44)).foregroundStyle(.secondary)
        }
        .accessibilityIdentifier("privacy-cover")
    }
}
