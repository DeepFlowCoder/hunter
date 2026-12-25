import SwiftUI

/// «Tu Mac no contesta», or «Esto no es tu Mac» when something answered on its address without proving it holds this
/// phone's key: what to check, in the order that usually finds it.
struct OutageView: View {
    enum Kind { case silent, notYourMac }

    let model: AppModel
    let kind: Kind

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Image(systemName: kind == .silent ? "desktopcomputer.trianglebadge.exclamationmark" : "lock.trianglebadge.exclamationmark")
                .font(.system(size: 44)).foregroundStyle(.secondary)
            Text(kind == .silent ? Copy.outageTitle : Copy.notYourMacTitle).font(.title2.bold())
                .accessibilityIdentifier(kind == .silent ? "outage-title" : "not-your-mac-title")
            if kind == .notYourMac { Text(Copy.notYourMacExplained) }
            ForEach(Array((kind == .silent ? Copy.outageChecks : Copy.notYourMacChecks).enumerated()), id: \.offset) { index, check in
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
