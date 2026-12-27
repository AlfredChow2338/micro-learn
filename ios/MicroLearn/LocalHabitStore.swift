import Foundation

enum LocalHabitStore {
    private static let completionsKey = "habit.localCompletionDays"
    private static let todayCountKey = "habit.localCompletedToday"
    private static let todayStampKey = "habit.localCompletedTodayStamp"

    static func recordCompletion(at date: Date = DateProvider.now) {
        let day = DateProvider.localDayString(for: date)
        var days = storedDays()
        days.append(day)
        UserDefaults.standard.set(days, forKey: completionsKey)

        let stamp = UserDefaults.standard.string(forKey: todayStampKey)
        let today = DateProvider.localDayString()
        if stamp == today {
            let count = UserDefaults.standard.integer(forKey: todayCountKey) + 1
            UserDefaults.standard.set(count, forKey: todayCountKey)
        } else {
            UserDefaults.standard.set(today, forKey: todayStampKey)
            UserDefaults.standard.set(1, forKey: todayCountKey)
        }
    }

    static func completedToday() -> Int {
        let today = DateProvider.localDayString()
        guard UserDefaults.standard.string(forKey: todayStampKey) == today else { return 0 }
        return UserDefaults.standard.integer(forKey: todayCountKey)
    }

    static func currentStreak() -> Int {
        let uniqueDays = Set(storedDays())
        guard !uniqueDays.isEmpty else { return 0 }
        let calendar = DateProvider.calendar
        let today = calendar.startOfDay(for: DateProvider.now)
        let todayKey = DateProvider.localDayString(for: today)
        let yesterday = calendar.date(byAdding: .day, value: -1, to: today) ?? today
        let yesterdayKey = DateProvider.localDayString(for: yesterday)

        var cursor: Date
        if uniqueDays.contains(todayKey) {
            cursor = today
        } else if uniqueDays.contains(yesterdayKey) {
            cursor = yesterday
        } else {
            return 0
        }

        var streak = 0
        while uniqueDays.contains(DateProvider.localDayString(for: cursor)) {
            streak += 1
            guard let previous = calendar.date(byAdding: .day, value: -1, to: cursor) else { break }
            cursor = previous
        }
        return streak
    }

    static func reset() {
        UserDefaults.standard.removeObject(forKey: completionsKey)
        UserDefaults.standard.removeObject(forKey: todayCountKey)
        UserDefaults.standard.removeObject(forKey: todayStampKey)
    }

    private static func storedDays() -> [String] {
        UserDefaults.standard.stringArray(forKey: completionsKey) ?? []
    }
}
