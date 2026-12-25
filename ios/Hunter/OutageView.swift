import SwiftUI

/// «Tu Mac no contesta», or «Esto no es tu Mac» when something answered on its address without proving it holds this
/// phone's key: what to check, in the order that usually finds it.
struct OutageView: View {
    enum Kind { case silent, notYourMac }

    let model: AppModel
    let kind: Kind

    var body: some View {
        FittedScroll {
            VStack(alignment: .leading, spacing: 16) {
                Image(systemName: kind == .silent ? "desktopcomputer.trianglebadge.exclamationmark" : "lock.trianglebadge.exclamationmark")
                    .font(.system(size: 44)).foregroundStyle(Palette.muted).accessibilityHidden(true)
                Text(kind == .silent ? Copy.outageTitle : Copy.notYourMacTitle)
                    .font(Typeface.ui(24, .medium, relativeTo: .title2)).foregroundStyle(Palette.fg)
                    .accessibilityIdentifier(kind == .silent ? "outage-title" : "not-your-mac-title")
                Group {
                    if kind == .notYourMac { Text(Copy.notYourMacExplained) }
                    ForEach(Array((kind == .silent ? Copy.outageChecks : Copy.notYourMacChecks).enumerated()), id: \.offset) { index, check in
                        HStack(alignment: .top, spacing: 8) {
                            Text("\(index + 1).").font(Typeface.mono(14)).monospacedDigit()
                            Text(check)
                        }
                    }
                }
                .font(Typeface.ui(15)).foregroundStyle(Palette.fg)
                Button(Copy.retry) { model.retry() }.buttonStyle(.hunterFilled)
                    .accessibilityIdentifier("retry-button")
                Button(Copy.pairAgain) { model.forget() }.buttonStyle(.hunterCaution)
                    .accessibilityIdentifier("pair-again-button")
            }
            .padding(32)
        }
    }
}
