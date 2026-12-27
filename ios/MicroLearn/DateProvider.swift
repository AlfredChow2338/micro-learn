import Foundation

enum DateProvider {
    private static let overrideNow: Date? = parseLaunchOverride()

    static var now: Date {
        overrideNow ?? Date()
    }

    static var calendar: Calendar {
        var calendar = Calendar.current
        calendar.timeZone = .current
        return calendar
    }

    static var timeZoneName: String {
        TimeZone.current.identifier
    }

    static var timeZoneOffsetMinutes: Int {
        TimeZone.current.secondsFromGMT(for: now) / 60
    }

    static func localDayString(for date: Date = now) -> String {
        let components = calendar.dateComponents([.year, .month, .day], from: date)
        let year = components.year ?? 1970
        let month = components.month ?? 1
        let day = components.day ?? 1
        return String(format: "%04d-%02d-%02d", year, month, day)
    }

    private static func parseLaunchOverride() -> Date? {
        let arguments = ProcessInfo.processInfo.arguments
        guard let index = arguments.firstIndex(of: "-UITestNowISO8601"),
              arguments.indices.contains(index + 1) else {
            return nil
        }
        let raw = arguments[index + 1]
        let withFraction = ISO8601DateFormatter()
        withFraction.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = withFraction.date(from: raw) {
            return date
        }
        let basic = ISO8601DateFormatter()
        basic.formatOptions = [.withInternetDateTime]
        return basic.date(from: raw)
    }
}

enum UITestRuntime {
    static var isUITesting: Bool {
        let arguments = ProcessInfo.processInfo.arguments
        if arguments.contains("-UITestMockNotifications") { return true }
        if arguments.contains("-UITesting") { return true }
        if arguments.contains("-UITestNowISO8601") { return true }
        return ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil
    }

    static var mockNotifications: Bool {
        ProcessInfo.processInfo.arguments.contains("-UITestMockNotifications") || isUITesting
    }
}
