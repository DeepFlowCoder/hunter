import SwiftUI

struct LockView: View {
    let model: AppModel
    let message: String?

    var body: some View {
        FittedScroll {
            VStack(spacing: 20) {
                Image(systemName: "lock.fill").font(.system(size: 44)).foregroundStyle(Palette.muted)
                    .accessibilityHidden(true)
                Text(Copy.lockedTitle).font(Typeface.ui(24, .medium, relativeTo: .title2)).foregroundStyle(Palette.fg)
                    .multilineTextAlignment(.center)
                if let message {
                    Text(message).font(Typeface.ui(15)).foregroundStyle(Palette.muted).multilineTextAlignment(.center)
                }
                Button(Copy.unlockButton) { Task { await model.unlock() } }
                    .buttonStyle(.hunterFilled)
                    .accessibilityIdentifier("unlock-button")
            }
            .padding(32)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("lock-screen")
    }
}
