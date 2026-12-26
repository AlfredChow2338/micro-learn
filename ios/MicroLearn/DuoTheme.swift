import SwiftUI

enum DuoTheme {
    static let snow = Color(hex: 0xFFFFFF)
    static let polar = Color(hex: 0xF7F7F7)
    static let swan = Color(hex: 0xE5E5E5)
    static let eel = Color(hex: 0x4B4B4B)
    static let wolf = Color(hex: 0x777777)
    static let hare = Color(hex: 0xAFAFAF)

    static let background = snow
    static let cardSurface = polar
    static let borderGray = swan
    static let eelInk = eel
    static let secondaryText = wolf
    static let disabledText = hare

    static let featherGreen = Color(hex: 0x58CC02)
    static let featherGreenLip = Color(hex: 0x478700)
    static let featherGreenText = Color(hex: 0x58A700)
    static let featherGreenSoft = Color(hex: 0xD7FFB8)
    static let featherGreenShine = Color(hex: 0x79D634)

    static let macawBlue = Color(hex: 0x1CB0F6)
    static let macawBlueLip = Color(hex: 0x1899D6)
    static let macawBlueFill = Color(hex: 0xDDF4FF)
    static let macawBlueBorder = Color(hex: 0x1CB0F6)

    static let cardinalRed = Color(hex: 0xFF4B4B)
    static let cardinalRedLip = Color(hex: 0xE53B3B)
    static let cardinalRedText = Color(hex: 0xD33131)
    static let cardinalRedSoft = Color(hex: 0xFFDFE0)

    static let beeGold = Color(hex: 0xFFC800)
    static let beeGoldLip = Color(hex: 0xE6A000)
    static let beeGoldShine = Color(hex: 0xFBE56D)
    static let beeGoldSoft = Color(hex: 0xFFF4CC)

    static let foxOrange = Color(hex: 0xFF9600)
    static let foxOrangeLip = Color(hex: 0xE08600)
    static let foxOrangeSoft = Color(hex: 0xFFE8C2)

    static let beetlePurple = Color(hex: 0xCE82FF)
    static let beetlePurpleLip = Color(hex: 0xA568CC)
    static let beetlePurpleEyebrow = Color(hex: 0xEDD1FF)
    static let conceptPurple = beetlePurple
    static let conceptPurpleLip = beetlePurpleLip
    static let conceptPurpleSoft = beetlePurpleEyebrow

    static let margin: CGFloat = 16
    static let buttonFaceHeight: CGFloat = 48
    static let buttonLip: CGFloat = 4
    static let buttonHeight: CGFloat = 52
    static let buttonRadius: CGFloat = 12
    static let outlineLip: CGFloat = 2
    static let tileLip: CGFloat = 3
    static let tileRadius: CGFloat = 13
    static let progressHeight: CGFloat = 16

    static func rounded(_ size: CGFloat, weight: Font.Weight = .bold) -> Font {
        .system(size: size, weight: weight, design: .rounded)
    }

    static let ctaFont = rounded(16, weight: .heavy)
    static let headingFont = rounded(26, weight: .heavy)
    static let titleFont = rounded(20, weight: .heavy)
    static let bodyFont = rounded(17, weight: .medium)
    static let captionFont = rounded(13, weight: .heavy)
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
    case fox
    case outline

    var fill: Color {
        switch self {
        case .primary: return DuoTheme.featherGreen
        case .secondary: return DuoTheme.macawBlue
        case .danger: return DuoTheme.cardinalRed
        case .gold: return DuoTheme.beeGold
        case .fox: return DuoTheme.foxOrange
        case .outline: return DuoTheme.snow
        }
    }

    var lip: Color {
        switch self {
        case .primary: return DuoTheme.featherGreenLip
        case .secondary: return DuoTheme.macawBlueLip
        case .danger: return DuoTheme.cardinalRedLip
        case .gold: return DuoTheme.beeGoldLip
        case .fox: return DuoTheme.foxOrangeLip
        case .outline: return DuoTheme.swan
        }
    }

    var foreground: Color {
        switch self {
        case .gold: return DuoTheme.eel
        case .outline: return DuoTheme.macawBlue
        default: return DuoTheme.snow
        }
    }

    var isOutline: Bool { self == .outline }
}

struct DuoFontModifier: ViewModifier {
    let size: CGFloat
    let weight: Font.Weight
    @ScaledMetric(relativeTo: .body) private var scale: CGFloat = 1

    init(size: CGFloat, weight: Font.Weight) {
        self.size = size
        self.weight = weight
        _scale = ScaledMetric(wrappedValue: 1, relativeTo: .body)
    }

    func body(content: Content) -> some View {
        content.font(.system(size: size * scale, weight: weight, design: .rounded))
    }
}

extension View {
    func duoFont(_ size: CGFloat, weight: Font.Weight = .bold) -> some View {
        modifier(DuoFontModifier(size: size, weight: weight))
    }
}
