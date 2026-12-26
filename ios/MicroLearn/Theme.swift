import SwiftUI

enum Theme {
    static let grid: CGFloat = 8
    static let margin: CGFloat = 16
    static let minTarget: CGFloat = 52
    static let progressHeight: CGFloat = 4
    static let corner: CGFloat = 14

    static func space(_ units: CGFloat) -> CGFloat { units * grid }
}

struct ThumbZoneLayout<Top: View, Bottom: View>: View {
    @ViewBuilder var top: Top
    @ViewBuilder var bottom: Bottom

    var body: some View {
        GeometryReader { proxy in
            VStack(spacing: 0) {
                top
                    .frame(maxWidth: .infinity, maxHeight: proxy.size.height * 0.65, alignment: .top)
                bottom
                    .frame(maxWidth: .infinity, maxHeight: proxy.size.height * 0.35, alignment: .bottom)
            }
        }
    }
}

struct PrimaryButtonStyle: ButtonStyle {
    var filled: Bool = true

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .frame(maxWidth: .infinity, minHeight: Theme.minTarget)
            .foregroundStyle(filled ? Color.white : Color.primary)
            .background(filled ? Color.accentColor : Color(.secondarySystemBackground))
            .clipShape(RoundedRectangle(cornerRadius: Theme.corner, style: .continuous))
            .opacity(configuration.isPressed ? 0.85 : 1)
    }
}
