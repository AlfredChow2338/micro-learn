import Foundation

enum RelativeTimestamp {
    static func label(for iso8601: String, now: Date = DateProvider.now) -> String {
        guard let date = parse(iso8601) else { return "" }
        let seconds = now.timeIntervalSince(date)
        if seconds < 45 {
            return "Just now"
        }
        if seconds < 3600 {
            let minutes = max(1, Int(seconds / 60))
            return "\(minutes)m ago"
        }
        if seconds < 86_400 {
            let hours = max(1, Int(seconds / 3600))
            return "\(hours)h ago"
        }
        if DateProvider.calendar.isDateInYesterday(date) {
            return "Yesterday"
        }
        let days = Int(seconds / 86_400)
        if days < 7 {
            return "\(max(days, 1))d ago"
        }
        let formatter = DateFormatter()
        formatter.calendar = DateProvider.calendar
        formatter.timeZone = DateProvider.calendar.timeZone
        formatter.dateStyle = .medium
        formatter.timeStyle = .none
        return formatter.string(from: date)
    }

    private static func parse(_ raw: String) -> Date? {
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
