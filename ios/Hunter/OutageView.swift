import SwiftUI

/// «Tu Mac no contesta»: what to check, in the order that usually finds it.
struct OutageView: View {
    let model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Image(systemName: "desktopcomputer.trianglebadge.exclamationmark").font(.system(size: 44)).foregroundStyle(.secondary)
            Text(Copy.outageTitle).font(.title2.bold()).accessibilityIdentifier("outage-title")
            ForEach(Array(Copy.outageChecks.enumerated()), id: \.offset) { index, check in
                HStack(alignment: .top, spacing: 8) {
                    Text("\(index + 1).").monospacedDigit()
                    Text(check)
                }
            }
            Button(Copy.retry) { model.retry() }.buttonStyle(.borderedProminent)
                .accessibilityIdentifier("retry-button")
            Button(Copy.pairAgain, role: .destructive) { model.forget() }.buttonStyle(.bordered)
        }
        .padding(32)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)
    }
}
