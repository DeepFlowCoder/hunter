import SwiftUI
import UIKit

/// The app's colours: the two `:root` palettes of the Mac's stylesheet (tooling/ui_base.py `CSS`), light paper and
/// warm-ink dark, token for token. tests/test_ios_palette.py reads this table against the stylesheet, so a colour
/// changed on one side fails there until the other follows. A token the dark block does not set keeps its light value.
enum Palette {
    static let tokens: [(name: String, light: String, dark: String)] = [
        ("bg", "f6f2e9", "161412"), ("fg", "1d2621", "ece6da"), ("muted", "55605a", "aca595"),
        ("line", "ddd5c4", "3a352d"), ("field", "78806f", "6f695d"), ("card", "fffdf8", "221f1b"),
        ("chip", "e6efe8", "243329"), ("apply", "2f6b4f", "7cc499"), ("on-apply", "ffffff", "10130f"),
        ("consider", "9e5510", "f0a35c"), ("on-consider", "ffffff", "10130f"), ("bar", "2f6b4f", "8fd0a8"),
        ("track", "ebe5d6", "4a443c"), ("err", "b8401f", "ff7a5c"), ("sunken", "efe9dc", "1b1916"),
        ("raised", "efe9dc", "2d2924"), ("faint", "a39f92", "6b655a"), ("consider-soft", "f6e8d2", "3a2b1a"),
        ("consider-ink", "8c4b0c", "f4b272"), ("err-soft", "f7e1d9", "3b211a"), ("err-ink", "9a3418", "ff9078"),
    ]

    static func color(_ name: String) -> Color {
        guard let token = tokens.first(where: { $0.name == name }) else { return .clear }
        return Color(UIColor { traits in
            UIColor(hex: traits.userInterfaceStyle == .dark ? token.dark : token.light)
        })
    }

    static let bg = color("bg")
    static let fg = color("fg")
    static let muted = color("muted")
    static let line = color("line")
    static let field = color("field")
    static let card = color("card")
    static let chip = color("chip")
    static let apply = color("apply")
    static let onApply = color("on-apply")
    static let consider = color("consider")
    static let onConsider = color("on-consider")
    static let bar = color("bar")
    static let track = color("track")
    static let err = color("err")
    static let sunken = color("sunken")
    static let raised = color("raised")
    static let considerSoft = color("consider-soft")
    static let considerInk = color("consider-ink")
    static let errSoft = color("err-soft")
    static let errInk = color("err-ink")
}

extension UIColor {
    convenience init(hex: String) {
        var value: UInt64 = 0
        Scanner(string: hex).scanHexInt64(&value)
        self.init(red: CGFloat((value >> 16) & 0xFF) / 255, green: CGFloat((value >> 8) & 0xFF) / 255,
                  blue: CGFloat(value & 0xFF) / 255, alpha: 1)
    }
}

/// The two typefaces the Mac serves (tooling/fonts), bundled as TrueType and registered by `UIAppFonts`: Space Grotesk
/// reads, JetBrains Mono is only for figures and the small uppercase label above a screen's title. Sizes are the
/// stylesheet's scale (13, 14, 15, 18, 24 px) and grow with Dynamic Type.
enum Typeface {
    static func ui(_ size: CGFloat, _ weight: Font.Weight = .regular, relativeTo style: Font.TextStyle = .body) -> Font {
        .custom("Space Grotesk", size: size, relativeTo: style).weight(weight)
    }

    static func mono(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font {
        .custom("JetBrains Mono", size: size, relativeTo: .caption).weight(weight)
    }
}
