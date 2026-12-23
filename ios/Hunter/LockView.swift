import SwiftUI

struct LockView: View {
    let model: AppModel
    let message: String?

    var body: some View {
        VStack(spacing: 20) {
            Image(systemName: "lock.fill").font(.system(size: 44)).foregroundStyle(.secondary)
            Text(Copy.lockedTitle).font(.title2.bold())
            if let message {
                Text(message).font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center)
            }
            Button(Copy.unlockButton) { Task { await model.unlock() } }
                .buttonStyle(.borderedProminent)
                .accessibilityIdentifier("unlock-button")
        }
        .padding(32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lock-screen")
    }
}
