import SwiftUI

enum DuoTheme {
    static let background = Color(hex: 0xFFFFFF)
    static let cardSurface = Color(hex: 0xF7F7F7)
    static let borderGray = Color(hex: 0xE5E5E5)

    static let featherGreen = Color(hex: 0x58CC02)
    static let featherGreenLip = Color(hex: 0x58A700)
    static let featherGreenSoft = Color(hex: 0xD7FFB8)
    static let featherGreenShine = Color(hex: 0x89E219)

    static let macawBlue = Color(hex: 0x1CB0F6)
    static let macawBlueLip = Color(hex: 0x1899D6)
    static let macawBlueFill = Color(hex: 0xDDF4FF)
    static let macawBlueBorder = Color(hex: 0x84D8FF)

    static let cardinalRed = Color(hex: 0xFF4B4B)
    static let cardinalRedLip = Color(hex: 0xEA2B2B)
    static let cardinalRedSoft = Color(hex: 0xFFDFE0)

    static let beeGold = Color(hex: 0xFFC800)
    static let beeGoldLip = Color(hex: 0xE5A400)
    static let beeGoldSoft = Color(hex: 0xFFF4CC)

    static let conceptPurple = Color(hex: 0xCE82FF)
    static let conceptPurpleLip = Color(hex: 0xA568CC)
    static let conceptPurpleSoft = Color(hex: 0xF6E8FF)

    static let eelInk = Color(hex: 0x3C3C3C)
    static let secondaryText = Color(hex: 0x777777)
    static let disabledText = Color(hex: 0xAFAFAF)

    static let margin: CGFloat = 16
    static let buttonHeight: CGFloat = 52
    static let buttonRadius: CGFloat = 16
    static let buttonLip: CGFloat = 4
    static let tileLip: CGFloat = 3
    static let progressHeight: CGFloat = 16

    static func rounded(_ size: CGFloat, weight: Font.Weight = .bold) -> Font {
        .system(size: size, weight: weight, design: .rounded)
    }

    static let ctaFont = rounded(16, weight: .heavy)
    static let headingFont = rounded(28, weight: .heavy)
    static let titleFont = rounded(22, weight: .bold)
    static let bodyFont = rounded(17, weight: .medium)
    static let captionFont = rounded(13, weight: .bold)
}

extension Color {
    init(hex: UInt32, opacity: Double = 1) {
        let red = Double((hex >> 16) & 0xFF) / 255
        let green = Double((hex >> 8) & 0xFF) / 255
        let blue = Double(hex & 0xFF) / 255
        self.init(.sRGB, red: red, green: green, blue: blue, opacity: opacity)
    }
}

enum DuoButtonKind {
    case primary
    case secondary
    case danger
    case gold

    var fill: Color {
        switch self {
        case .primary: return DuoTheme.featherGreen
        case .secondary: return DuoTheme.macawBlue
        case .danger: return DuoTheme.cardinalRed
        case .gold: return DuoTheme.beeGold
        }
    }

    var lip: Color {
        switch self {
        case .primary: return DuoTheme.featherGreenLip
        case .secondary: return DuoTheme.macawBlueLip
        case .danger: return DuoTheme.cardinalRedLip
        case .gold: return DuoTheme.beeGoldLip
        }
    }

    var foreground: Color {
        switch self {
        case .gold: return DuoTheme.eelInk
        default: return .white
        }
    }
}
