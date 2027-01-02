import SwiftUI
import UIKit

struct DuoButtonStyle: ButtonStyle {
    var kind: DuoButtonKind = .primary
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed && isEnabled
        let lip = kind.isOutline ? DuoTheme.outlineLip : DuoTheme.buttonLip
        let pressTravel: CGFloat = kind.isOutline ? 2 : 4
        let radius = DuoTheme.buttonRadius
        let totalHeight = isEnabled ? DuoTheme.buttonFaceHeight + lip : DuoTheme.buttonHeight

        ZStack(alignment: .top) {
            if isEnabled {
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .fill(kind.lip)
                    .frame(maxWidth: .infinity)
                    .frame(height: totalHeight)
            } else {
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .fill(DuoTheme.swan)
                    .frame(maxWidth: .infinity)
                    .frame(height: DuoTheme.buttonHeight)
            }

            configuration.label
                .duoFont(16, weight: .heavy)
                .textCase(.uppercase)
                .tracking(0.8)
                .foregroundStyle(isEnabled ? kind.foreground : DuoTheme.hare)
                .frame(maxWidth: .infinity)
                .frame(height: isEnabled ? DuoTheme.buttonFaceHeight : DuoTheme.buttonHeight)
                .background {
                    RoundedRectangle(cornerRadius: radius, style: .continuous)
                        .fill(isEnabled ? kind.fill : DuoTheme.swan)
                        .overlay {
                            if isEnabled && kind.isOutline {
                                RoundedRectangle(cornerRadius: radius, style: .continuous)
                                    .stroke(DuoTheme.swan, lineWidth: 2)
                            }
                        }
                }
                .offset(y: pressed ? pressTravel : 0)
        }
        .frame(maxWidth: .infinity)
        .frame(height: totalHeight, alignment: .top)
        .onChange(of: configuration.isPressed) { _, isPressed in
            if isPressed && isEnabled {
                Haptics.tap()
            }
        }
    }
}

enum DuoOptionState: Equatable {
    case idle
    case selected
    case correct
    case wrong
    case revealedCorrect
    case faded
}

typealias DuoChoiceState = DuoOptionState

struct DuoOptionCard: View {
    let title: String
    var state: DuoOptionState = .idle
    var isEnabled: Bool = true
    var accessibilityHintText: String = "Answer option"
    var action: () -> Void

    var body: some View {
        Button {
            Haptics.select()
            action()
        } label: {
            Text(title)
                .duoFont(17, weight: .semibold)
                .foregroundStyle(titleColor)
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
                .padding(.horizontal, 16)
                .padding(.vertical, 10)
        }
        .buttonStyle(DuoOptionCardStyle(state: state))
        .disabled(!isEnabled)
        .accessibilityLabel(title)
        .accessibilityHint(accessibilityHintText)
        .accessibilityIdentifier("session.mcq.option.\(title)")
        .accessibilityAddTraits(state == .selected ? [.isSelected] : [])
    }

    private var titleColor: Color {
        switch state {
        case .idle: return DuoTheme.eel
        case .selected: return DuoTheme.macawBlue
        case .correct, .revealedCorrect: return DuoTheme.featherGreenText
        case .wrong: return DuoTheme.cardinalRedText
        case .faded: return DuoTheme.hare
        }
    }
}

struct DuoChoiceTile: View {
    let index: Int
    let title: String
    var state: DuoOptionState = .idle
    var isEnabled: Bool = true
    var action: () -> Void

    var body: some View {
        DuoOptionCard(
            title: title,
            state: state,
            isEnabled: isEnabled,
            accessibilityHintText: "Option \(index)",
            action: action
        )
    }
}

private struct DuoOptionCardStyle: ButtonStyle {
    var state: DuoOptionState

    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed
        ZStack(alignment: .top) {
            RoundedRectangle(cornerRadius: DuoTheme.tileRadius, style: .continuous)
                .fill(lipColor)
            configuration.label
                .background {
                    RoundedRectangle(cornerRadius: DuoTheme.tileRadius, style: .continuous)
                        .fill(fillColor)
                        .overlay {
                            RoundedRectangle(cornerRadius: DuoTheme.tileRadius, style: .continuous)
                                .stroke(borderColor, lineWidth: 2)
                        }
                }
                .offset(y: pressed ? 3 : 0)
        }
        .padding(.bottom, DuoTheme.tileLip)
    }

    private var fillColor: Color {
        switch state {
        case .idle, .faded, .revealedCorrect: return DuoTheme.snow
        case .selected: return DuoTheme.macawBlueFill
        case .correct: return DuoTheme.featherGreenSoft
        case .wrong: return DuoTheme.cardinalRedSoft
        }
    }

    private var borderColor: Color {
        switch state {
        case .idle, .faded: return DuoTheme.swan
        case .selected: return DuoTheme.macawBlue
        case .correct, .revealedCorrect: return DuoTheme.featherGreen
        case .wrong: return DuoTheme.cardinalRed
        }
    }

    private var lipColor: Color {
        switch state {
        case .idle, .faded: return DuoTheme.swan
        case .selected: return DuoTheme.macawBlue
        case .correct, .revealedCorrect: return DuoTheme.featherGreen
        case .wrong: return DuoTheme.cardinalRed
        }
    }
}

struct DuoProgressBar: View {
    var progress: CGFloat
    var isCombo: Bool = false

    var body: some View {
        GeometryReader { proxy in
            let clamped = min(max(progress, 0), 1)
            let fillWidth = proxy.size.width * clamped
            let showGleam = fillWidth > 24

            ZStack(alignment: .leading) {
                Capsule()
                    .fill(DuoTheme.swan)

                Capsule()
                    .fill(isCombo ? DuoTheme.beeGold : DuoTheme.featherGreen)
                    .frame(width: max(fillWidth, clamped > 0 ? DuoTheme.progressHeight : 0))
                    .overlay(alignment: .top) {
                        if showGleam {
                            Capsule()
                                .fill(isCombo ? DuoTheme.beeGoldShine : DuoTheme.featherGreenShine)
                                .frame(height: 4)
                                .padding(.horizontal, 8)
                                .padding(.top, 4)
                        }
                    }
                    .clipShape(Capsule())
            }
        }
        .frame(height: DuoTheme.progressHeight)
        .animation(.spring(response: 0.4, dampingFraction: 0.85), value: progress)
        .animation(.spring(response: 0.4, dampingFraction: 0.85), value: isCombo)
        .accessibilityLabel("Progress")
        .accessibilityValue("\(Int((min(max(progress, 0), 1) * 100).rounded())) percent")
    }
}

struct DuoFeedbackBanner: View {
    let isCorrect: Bool
    let title: String
    let detail: String
    var correctAnswer: String? = nil
    var actionTitle: String
    var accessory: AnyView? = nil
    var action: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .center, spacing: 10) {
                Image(systemName: isCorrect ? "checkmark.circle.fill" : "xmark.circle.fill")
                    .font(.system(size: 28, weight: .bold))
                    .foregroundStyle(isCorrect ? DuoTheme.featherGreenText : DuoTheme.cardinalRedText)
                    .accessibilityHidden(true)

                Text(title)
                    .duoFont(24, weight: .heavy)
                    .foregroundStyle(isCorrect ? DuoTheme.featherGreenText : DuoTheme.cardinalRedText)
            }

            if let correctAnswer, !isCorrect {
                Text("Correct answer: \(correctAnswer)")
                    .duoFont(16, weight: .bold)
                    .foregroundStyle(DuoTheme.cardinalRedText)
            }

            if !detail.isEmpty {
                Text(detail)
                    .duoFont(17, weight: .medium)
                    .foregroundStyle(DuoTheme.eel)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if let accessory {
                accessory
            }

            Button(actionTitle, action: action)
                .buttonStyle(DuoButtonStyle(kind: isCorrect ? .primary : .danger))
                .accessibilityLabel(actionTitle)
                .accessibilityIdentifier("session.feedbackAction")
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.top, 20)
        .padding(.bottom, 16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background((isCorrect ? DuoTheme.featherGreenSoft : DuoTheme.cardinalRedSoft).ignoresSafeArea(edges: .bottom))
        .transition(reduceMotion ? .opacity : .move(edge: .bottom).combined(with: .opacity))
    }
}

struct DuoStatCard: View {
    let title: String
    let value: String
    var kind: DuoButtonKind = .primary
    var valueSize: CGFloat = 28

    var body: some View {
        VStack(spacing: 0) {
            Text(title)
                .duoFont(13, weight: .heavy)
                .tracking(0.8)
                .foregroundStyle(DuoTheme.snow)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)

            Text(value)
                .duoFont(valueSize, weight: .heavy)
                .multilineTextAlignment(.center)
                .minimumScaleFactor(0.7)
                .lineLimit(2)
                .foregroundStyle(kind.fill)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 18)
                .background(DuoTheme.snow)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                .padding(.horizontal, 6)
                .padding(.bottom, 6)
        }
        .background {
            ZStack(alignment: .bottom) {
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .fill(kind.lip)
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .fill(kind.fill)
                    .padding(.bottom, 4)
            }
        }
        .padding(.bottom, 4)
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(title) \(value)")
    }
}

struct DuoCardSurface<Content: View>: View {
    var border: Color = DuoTheme.swan
    var lip: Color = DuoTheme.swan
    var radius: CGFloat = 16
    var lipHeight: CGFloat = 2
    @ViewBuilder var content: Content

    var body: some View {
        content
            .background {
                ZStack(alignment: .bottom) {
                    RoundedRectangle(cornerRadius: radius, style: .continuous)
                        .fill(lip)
                    RoundedRectangle(cornerRadius: radius, style: .continuous)
                        .fill(DuoTheme.snow)
                        .padding(.bottom, lipHeight)
                }
            }
            .overlay {
                RoundedRectangle(cornerRadius: radius, style: .continuous)
                    .stroke(border, lineWidth: 2)
                    .padding(.bottom, lipHeight)
            }
    }
}

struct DuoPill: View {
    let text: String
    var fill: Color = DuoTheme.polar
    var foreground: Color = DuoTheme.wolf
    var border: Color = DuoTheme.swan

    var body: some View {
        Text(text)
            .duoFont(12, weight: .heavy)
            .foregroundStyle(foreground)
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(fill)
            .clipShape(Capsule())
            .overlay {
                Capsule().stroke(border, lineWidth: 1.5)
            }
    }
}

struct DuoTextField: View {
    let placeholder: String
    @Binding var text: String
    var keyboard: UIKeyboardType = .default
    var isFocused: Bool = false

    var body: some View {
        TextField(placeholder, text: $text)
            .duoFont(17, weight: .medium)
            .foregroundStyle(DuoTheme.eel)
            .keyboardType(keyboard)
            .padding(.horizontal, 14)
            .frame(maxWidth: .infinity, minHeight: 48, alignment: .leading)
            .background(DuoTheme.snow)
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .stroke(isFocused ? DuoTheme.macawBlue : DuoTheme.swan, lineWidth: 2)
            }
            .padding(3)
            .background {
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(isFocused ? DuoTheme.macawBlueFill : Color.clear)
            }
    }
}

struct DuoIconBadge: View {
    let systemName: String
    var fill: Color = DuoTheme.macawBlue
    var lip: Color = DuoTheme.macawBlueLip
    var size: CGFloat = 40

    var body: some View {
        Image(systemName: systemName)
            .font(.system(size: size * 0.42, weight: .bold, design: .rounded))
            .foregroundStyle(DuoTheme.snow)
            .frame(width: size, height: size)
            .background {
                ZStack(alignment: .bottom) {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(lip)
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(fill)
                        .padding(.bottom, 3)
                }
            }
            .accessibilityHidden(true)
    }
}

struct DuoFlowLayout: Layout {
    var spacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        arrange(proposal: proposal, subviews: subviews).size
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let result = arrange(proposal: proposal, subviews: subviews)
        for (index, origin) in result.origins.enumerated() {
            subviews[index].place(
                at: CGPoint(x: bounds.minX + origin.x, y: bounds.minY + origin.y),
                proposal: .unspecified
            )
        }
    }

    private func arrange(proposal: ProposedViewSize, subviews: Subviews) -> (origins: [CGPoint], size: CGSize) {
        let maxWidth = proposal.width ?? .infinity
        var origins: [CGPoint] = []
        var x: CGFloat = 0
        var y: CGFloat = 0
        var rowHeight: CGFloat = 0
        var width: CGFloat = 0

        for subview in subviews {
            let size = subview.sizeThatFits(.unspecified)
            if x > 0, x + size.width > maxWidth {
                x = 0
                y += rowHeight + spacing
                rowHeight = 0
            }
            origins.append(CGPoint(x: x, y: y))
            rowHeight = max(rowHeight, size.height)
            x += size.width + spacing
            width = max(width, x - spacing)
        }

        return (origins, CGSize(width: width, height: y + rowHeight))
    }
}

#Preview("Buttons") {
    VStack(spacing: 16) {
        Button("Continue") {}
            .buttonStyle(DuoButtonStyle(kind: .primary))
        Button("Done") {}
            .buttonStyle(DuoButtonStyle(kind: .secondary))
        Button("Got it") {}
            .buttonStyle(DuoButtonStyle(kind: .danger))
        Button("Review again") {}
            .buttonStyle(DuoButtonStyle(kind: .outline))
        Button("Check") {}
            .buttonStyle(DuoButtonStyle(kind: .primary))
            .disabled(true)
    }
    .padding()
    .background(DuoTheme.snow)
}

#Preview("Option cards") {
    VStack(spacing: 12) {
        DuoOptionCard(title: "Default option", state: .idle) {}
        DuoOptionCard(title: "Selected option", state: .selected) {}
        DuoOptionCard(title: "Correct option", state: .correct) {}
        DuoOptionCard(title: "Wrong option", state: .wrong) {}
        DuoOptionCard(title: "Revealed correct", state: .revealedCorrect) {}
        DuoOptionCard(title: "Faded option", state: .faded) {}
    }
    .padding()
    .background(DuoTheme.snow)
}

#Preview("Progress and stats") {
    VStack(spacing: 20) {
        DuoProgressBar(progress: 0.45)
        DuoProgressBar(progress: 0.7, isCombo: true)
        HStack(spacing: 12) {
            DuoStatCard(title: "ACCURACY", value: "80%", kind: .primary)
            DuoStatCard(title: "TIME", value: "48s", kind: .secondary)
        }
        DuoFeedbackBanner(
            isCorrect: true,
            title: "Nice!",
            detail: "Gradient descent updates weights opposite the gradient.",
            actionTitle: "Continue"
        ) {}
        DuoFeedbackBanner(
            isCorrect: false,
            title: "Incorrect",
            detail: "The learning rate scales each update step.",
            correctAnswer: "learning rate",
            actionTitle: "Got it"
        ) {}
    }
    .padding()
    .background(DuoTheme.snow)
}
