import HunterCore
import SwiftUI

/// Where the person is once Face ID has opened the app: Por decidir as the native deck, and Hunter's own pages for the
/// rest, behind one bar. Both stay alive while the other shows, so a card half dealt and a page half read are still
/// there on return.
struct MainView: View {
    let model: AppModel
    let endpoint: Endpoint
    let session: MacSession

    var body: some View {
        VStack(spacing: 0) {
            ZStack {
                if let deck = model.deck {
                    DeckView(model: deck, openCase: { model.openCase($0) })
                        .opacity(model.tab == .decide ? 1 : 0)
                        .allowsHitTesting(model.tab == .decide)
                        .accessibilityHidden(model.tab != .decide)
                }
                if model.webStarted {
                    HunterWebView(model: model, endpoint: endpoint, session: session, initialPath: model.webPath)
                        .id(model.webEpoch)
                        .opacity(model.tab == .decide ? 0 : 1)
                        .allowsHitTesting(model.tab != .decide)
                        .accessibilityHidden(model.tab == .decide)
                }
            }
            TabBar(model: model)
        }
    }
}

struct TabBar: View {
    let model: AppModel

    var body: some View {
        HStack(spacing: 0) {
            item(.decide, Copy.tabDecide, "rectangle.stack", "tab-decide")
            item(.curso, Copy.tabCurso, "arrow.triangle.2.circlepath", "tab-curso")
            item(.despues, Copy.tabDespues, "clock", "tab-despues")
            item(.historial, Copy.tabHistorial, "chart.bar", "tab-historial")
        }
        .background(Palette.card.overlay(alignment: .top) { Rectangle().fill(Palette.line).frame(height: 1) })
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }

    // Past xxxLarge «Por decidir» no longer fits a quarter of the screen, and at the largest sizes every label broke
    // letter by letter. So the labels stop growing at xxxLarge and keep to one line, the scale factor absorbing a
    // narrower screen, Display Zoom or Bold Text; at the accessibility sizes a long press shows the tab large instead,
    // as the system's own tab bars do.
    private func item(_ tab: MainTab, _ title: String, _ icon: String, _ id: String) -> some View {
        let selected = model.tab == tab
        return Button { model.select(tab) } label: {
            VStack(spacing: 2) {
                Image(systemName: icon).font(.system(size: 18))
                Text(title).font(Typeface.ui(13, .medium)).lineLimit(1).minimumScaleFactor(0.8)
            }
            .frame(maxWidth: .infinity, minHeight: 49)
            .foregroundStyle(selected ? Palette.bar : Palette.muted)
        }
        .accessibilityShowsLargeContentViewer { Label(title, systemImage: icon) }
        .accessibilityAddTraits(selected ? .isSelected : [])
        .accessibilityIdentifier(id)
    }
}
