import SwiftUI

@main
struct HunterApp: App {
    @State private var model = AppModel()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView(model: model)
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

    var body: some View {
        switch model.phase {
        case .pairing(let message):
            PairView(model: model, message: message)
        case .locked(let message):
            LockView(model: model, message: message)
        case .web:
            if let endpoint = model.endpoint, let secret = model.secret {
                HunterWebView(model: model, endpoint: endpoint, secret: secret)
                    .id(model.webEpoch)
                    .ignoresSafeArea(.container, edges: .bottom)
            }
        case .outage:
            OutageView(model: model)
        }
    }
}
