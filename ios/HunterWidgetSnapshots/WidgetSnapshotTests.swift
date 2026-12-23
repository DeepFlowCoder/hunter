import HunterCore
import SwiftUI
import WidgetKit
import XCTest

/// Draws each widget size to a PNG kept as a CI artifact (xcresult attachments), once as the home screen shows it
/// and once with privacy redaction, which is how a locked iPhone shows the same widget. The sizes are the points of
/// an iPhone 16 Pro's widgets.
@MainActor
final class WidgetSnapshotTests: XCTestCase {
    private let made = Date(timeIntervalSince1970: 1_797_943_260) // 2026-12-22 06:41 America/Monterrey
    private let sentence = "Va bien · 2 decisiones · 1 respondió · Entrevista: Kiln"

    private let sizes: [(String, WidgetFamily, CGSize)] = [
        ("small", .systemSmall, CGSize(width: 158, height: 158)),
        ("medium", .systemMedium, CGSize(width: 338, height: 158)),
        ("lock-rectangular", .accessoryRectangular, CGSize(width: 172, height: 76)),
        ("lock-inline", .accessoryInline, CGSize(width: 234, height: 26)),
    ]

    private func render(_ name: String, _ family: WidgetFamily, _ size: CGSize, _ content: WidgetContent,
                        locked: Bool) throws {
        let isLock = family == .accessoryRectangular || family == .accessoryInline
        let view = SentenceWidgetContent(content: content, family: family)
            .environment(\.redactionReasons, locked ? .privacy : [])
            .padding(isLock ? 6 : 16)
            .frame(width: size.width, height: size.height)
            .background(isLock ? Color.black : Color(white: 0.92))
            .environment(\.colorScheme, isLock ? .dark : .light)
            .environment(\.timeZone, TimeZone(identifier: "America/Monterrey")!)
        let renderer = ImageRenderer(content: view)
        renderer.scale = 3
        let image = try XCTUnwrap(renderer.uiImage, "\(name) did not render")
        let attachment = XCTAttachment(image: image)
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        XCTAssertGreaterThan(image.size.width, 0)
    }

    func testEverySizeInEveryStateRenders() throws {
        let states: [(String, WidgetContent)] = [
            ("sentence", .sentence(sentence, madeAt: made)),
            ("last-known", .lastKnown(sentence, madeAt: made)),
            ("mac-silent", .macSilent),
        ]
        for (state, content) in states {
            for (sizeName, family, size) in sizes {
                try render("\(sizeName)-\(state)", family, size, content, locked: false)
            }
        }
        for (sizeName, family, size) in sizes {
            try render("\(sizeName)-sentence-locked", family, size, .sentence(sentence, madeAt: made), locked: true)
        }
    }
}
