import SwiftUI
import UIKit

struct DuoButtonStyle: ButtonStyle {
    var kind: DuoButtonKind = .primary
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed && isEnabled
        configuration.label
            .font(DuoTheme.ctaFont)
            .textCase(.uppercase)
            .tracking(0.6)
            .foregroundStyle(isEnabled ? kind.foreground : DuoTheme.disabledText)
            .frame(maxWidth: .infinity)
            .frame(height: DuoTheme.buttonHeight)
            .background {
                ZStack(alignment: .bottom) {
                    RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                        .fill(isEnabled ? kind.lip : DuoTheme.borderGray)
                    RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                        .fill(isEnabled ? kind.fill : DuoTheme.borderGray)
                        .padding(.bottom, isEnabled ? (pressed ? 0 : DuoTheme.buttonLip) : 0)
                }
            }
            .offset(y: pressed ? 3 : 0)
            .animation(.easeOut(duration: 0.08), value: pressed)
            .onChange(of: configuration.isPressed) { _, isPressed in
                if isPressed && isEnabled {
                    Haptics.tap()
                }
            }
    }
}

enum DuoChoiceState: Equatable {
    case idle
    case selected
    case correct
    case wrong
    case revealedCorrect
}

struct DuoChoiceTile: View {
    let index: Int
    let title: String
    var state: DuoChoiceState = .idle
    var isEnabled: Bool = true
    var action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(alignment: .center, spacing: 12) {
                Text("\(index)")
                    .font(DuoTheme.rounded(15, weight: .heavy))
                    .foregroundStyle(badgeForeground)
                    .frame(width: 32, height: 32)
                    .background(badgeFill)
                    .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))
                    .overlay {
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .stroke(badgeBorder, lineWidth: 2)
                    }

                Text(title)
                    .font(DuoTheme.rounded(17, weight: .semibold))
                    .foregroundStyle(titleColor)
                    .multilineTextAlignment(.leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 12)
            .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
        }
        .buttonStyle(DuoChoiceTileStyle(state: state))
        .disabled(!isEnabled)
        .animation(.spring(response: 0.28, dampingFraction: 0.82), value: state)
    }

    private var titleColor: Color {
        switch state {
        case .idle: return DuoTheme.eelInk
        case .selected: return DuoTheme.macawBlueLip
        case .correct, .revealedCorrect: return DuoTheme.featherGreenLip
        case .wrong: return DuoTheme.cardinalRedLip
        }
    }

    private var badgeFill: Color {
        switch state {
        case .idle: return DuoTheme.background
        case .selected: return DuoTheme.macawBlue
        case .correct, .revealedCorrect: return DuoTheme.featherGreen
        case .wrong: return DuoTheme.cardinalRed
        }
    }

    private var badgeForeground: Color {
        state == .idle ? DuoTheme.secondaryText : .white
    }

    private var badgeBorder: Color {
        switch state {
        case .idle: return DuoTheme.borderGray
        case .selected: return DuoTheme.macawBlue
        case .correct, .revealedCorrect: return DuoTheme.featherGreen
        case .wrong: return DuoTheme.cardinalRed
        }
    }
}

private struct DuoChoiceTileStyle: ButtonStyle {
    var state: DuoChoiceState

    func makeBody(configuration: Configuration) -> some View {
        let pressed = configuration.isPressed
        configuration.label
            .background {
                ZStack(alignment: .bottom) {
                    RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                        .fill(lipColor)
                    RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                        .fill(fillColor)
                        .padding(.bottom, pressed ? 0 : DuoTheme.tileLip)
                }
            }
            .overlay {
                RoundedRectangle(cornerRadius: DuoTheme.buttonRadius, style: .continuous)
                    .stroke(borderColor, lineWidth: 2)
                    .padding(.bottom, pressed ? 0 : DuoTheme.tileLip)
            }
            .offset(y: pressed ? 2 : 0)
            .animation(.easeOut(duration: 0.08), value: pressed)
    }

    private var fillColor: Color {
        switch state {
        case .idle: return DuoTheme.background
        case .selected: return DuoTheme.macawBlueFill
        case .correct, .revealedCorrect: return DuoTheme.featherGreenSoft
        case .wrong: return DuoTheme.cardinalRedSoft
        }
    }

    private var borderColor: Color {
        switch state {
        case .idle: return DuoTheme.borderGray
        case .selected: return DuoTheme.macawBlueBorder
        case .correct, .revealedCorrect: return DuoTheme.featherGreen
        case .wrong: return DuoTheme.cardinalRed
        }
    }

    private var lipColor: Color {
        switch state {
        case .idle: return DuoTheme.borderGray
        case .selected: return DuoTheme.macawBlueLip
        case .correct, .revealedCorrect: return DuoTheme.featherGreenLip
        case .wrong: return DuoTheme.cardinalRedLip
        }
    }
}

struct DuoProgressBar: View {
    var progress: CGFloat

    var body: some View {
        GeometryReader { proxy in
            let clamped = min(max(progress, 0), 1)
            let fillWidth = max(proxy.size.width * clamped, clamped > 0 ? DuoTheme.progressHeight : 0)

            ZStack(alignment: .leading) {
                Capsule()
                    .fill(DuoTheme.borderGray)

                Capsule()
                    .fill(DuoTheme.featherGreen)
                    .frame(width: fillWidth)
                    .overlay(alignment: .top) {
                        Capsule()
                            .fill(DuoTheme.featherGreenShine)
                            .frame(height: 4)
                            .padding(.horizontal, 6)
                            .padding(.top, 3)
                            .opacity(clamped > 0.08 ? 1 : 0)
                    }
                    .clipShape(Capsule())
            }
        }
        .frame(height: DuoTheme.progressHeight)
        .animation(.spring(response: 0.45, dampingFraction: 0.86), value: progress)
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
    var action: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .center, spacing: 10) {
                Image(systemName: isCorrect ? "checkmark.circle.fill" : "xmark.circle.fill")
                    .font(.system(size: 28, weight: .bold, design: .rounded))
                    .foregroundStyle(isCorrect ? DuoTheme.featherGreenLip : DuoTheme.cardinalRedLip)

                Text(title)
                    .font(DuoTheme.rounded(24, weight: .heavy))
                    .foregroundStyle(isCorrect ? DuoTheme.featherGreenLip : DuoTheme.cardinalRedLip)
            }

            if let correctAnswer, !isCorrect {
                Text("Correct answer: \(correctAnswer)")
                    .font(DuoTheme.rounded(16, weight: .bold))
                    .foregroundStyle(DuoTheme.cardinalRedLip)
            }

            if !detail.isEmpty {
                Text(detail)
                    .font(DuoTheme.bodyFont)
                    .foregroundStyle(DuoTheme.eelInk)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Button(actionTitle, action: action)
                .buttonStyle(DuoButtonStyle(kind: isCorrect ? .primary : .danger))
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.top, 20)
        .padding(.bottom, 16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background((isCorrect ? DuoTheme.featherGreenSoft : DuoTheme.cardinalRedSoft).ignoresSafeArea(edges: .bottom))
        .transition(.move(edge: .bottom).combined(with: .opacity))
    }
}

struct DuoStatCard: View {
    let title: String
    let value: String
    var kind: DuoButtonKind = .primary

    var body: some View {
        VStack(spacing: 0) {
            Text(title)
                .font(DuoTheme.captionFont)
                .tracking(0.8)
                .foregroundStyle(.white)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)

            Text(value)
                .font(DuoTheme.rounded(28, weight: .heavy))
                .foregroundStyle(kind.fill)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 18)
                .background(DuoTheme.background)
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
    }
}

struct DuoCardSurface<Content: View>: View {
    var border: Color = DuoTheme.borderGray
    var lip: Color = DuoTheme.borderGray
    @ViewBuilder var content: Content

    var body: some View {
        content
            .background {
                ZStack(alignment: .bottom) {
                    RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .fill(lip)
                    RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .fill(DuoTheme.background)
                        .padding(.bottom, DuoTheme.tileLip)
                }
            }
            .overlay {
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .stroke(border, lineWidth: 2)
                    .padding(.bottom, DuoTheme.tileLip)
            }
    }
}

struct DuoPill: View {
    let text: String
    var fill: Color = DuoTheme.cardSurface
    var foreground: Color = DuoTheme.secondaryText
    var border: Color = DuoTheme.borderGray

    var body: some View {
        Text(text)
            .font(DuoTheme.captionFont)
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

    var body: some View {
        TextField(placeholder, text: $text)
            .font(DuoTheme.bodyFont)
            .foregroundStyle(DuoTheme.eelInk)
            .keyboardType(keyboard)
            .padding(.horizontal, 14)
            .frame(maxWidth: .infinity, minHeight: 52, alignment: .leading)
            .background {
                ZStack(alignment: .bottom) {
                    RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .fill(DuoTheme.borderGray)
                    RoundedRectangle(cornerRadius: 16, style: .continuous)
                        .fill(DuoTheme.background)
                        .padding(.bottom, DuoTheme.tileLip)
                }
            }
            .overlay {
                RoundedRectangle(cornerRadius: 16, style: .continuous)
                    .stroke(DuoTheme.borderGray, lineWidth: 2)
                    .padding(.bottom, DuoTheme.tileLip)
            }
    }
}

struct DuoIconBadge: View {
    let systemName: String
    var fill: Color = DuoTheme.macawBlue
    var lip: Color = DuoTheme.macawBlueLip

    var body: some View {
        Image(systemName: systemName)
            .font(.system(size: 18, weight: .bold, design: .rounded))
            .foregroundStyle(.white)
            .frame(width: 44, height: 44)
            .background {
                ZStack(alignment: .bottom) {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(lip)
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(fill)
                        .padding(.bottom, 3)
                }
            }
    }
}
