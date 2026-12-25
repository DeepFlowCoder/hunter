import SwiftUI

/// The app's buttons in Hunter's own colours and type: one filled button per screen or sheet, the rest quiet. A system
/// style would bring the system's blue and letters, which no `Palette` token or `Typeface` knows.
struct HunterButtonStyle: ButtonStyle {
    enum Kind { case filled, quiet, caution }

    let kind: Kind

    func makeBody(configuration: Configuration) -> some View {
        StyledLabel(kind: kind, configuration: configuration)
    }

    private struct StyledLabel: View {
        let kind: Kind
        let configuration: ButtonStyleConfiguration
        @Environment(\.isEnabled) private var enabled

        var body: some View {
            configuration.label
                .font(Typeface.ui(15, .semibold))
                .multilineTextAlignment(.center)
                .foregroundStyle(ink)
                .padding(.horizontal, 14).padding(.vertical, 10)
                .frame(maxWidth: .infinity, minHeight: 44)
                .background(RoundedRectangle(cornerRadius: 10).fill(fill))
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(kind == .filled ? Color.clear : Palette.line, lineWidth: 1))
                .opacity(enabled ? (configuration.isPressed ? 0.8 : 1) : 0.5)
                .contentShape(RoundedRectangle(cornerRadius: 10))
        }

        private var ink: Color {
            switch kind {
            case .filled: return Palette.onApply
            case .quiet: return Palette.fg
            case .caution: return Palette.errInk
            }
        }

        private var fill: Color { kind == .filled ? Palette.apply : Palette.raised }
    }
}

extension ButtonStyle where Self == HunterButtonStyle {
    static var hunterFilled: HunterButtonStyle { HunterButtonStyle(kind: .filled) }
    static var hunterQuiet: HunterButtonStyle { HunterButtonStyle(kind: .quiet) }
    static var hunterCaution: HunterButtonStyle { HunterButtonStyle(kind: .caution) }
}

/// A screen's column that grows with Dynamic Type instead of clipping: centred while it fits, scrolling once it does not.
struct FittedScroll<Content: View>: View {
    var alignment: Alignment = .center
    @ViewBuilder let content: Content

    var body: some View {
        GeometryReader { proxy in
            ScrollView {
                content.frame(maxWidth: .infinity, minHeight: proxy.size.height, alignment: alignment)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .background(Palette.bg.ignoresSafeArea())
    }
}
