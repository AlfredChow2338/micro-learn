import Foundation
import Observation
import UserNotifications

enum ReminderPreset: String, CaseIterable, Identifiable {
    case morning
    case lunch
    case evening

    var id: String { rawValue }

    var title: String {
        switch self {
        case .morning: return "Morning"
        case .lunch: return "Lunch"
        case .evening: return "Evening"
        }
    }

    var timeLabel: String {
        switch self {
        case .morning: return "8:30 AM"
        case .lunch: return "12:30 PM"
        case .evening: return "8:30 PM"
        }
    }

    var hour: Int {
        switch self {
        case .morning: return 8
        case .lunch: return 12
        case .evening: return 20
        }
    }

    var minute: Int { 30 }

    var accessibilityIdentifier: String {
        switch self {
        case .morning: return "reminder.preset.morning"
        case .lunch: return "reminder.preset.lunch"
        case .evening: return "reminder.preset.evening"
        }
    }
}

@MainActor
@Observable
final class ReminderManager {
    var isEnabled: Bool
    var preset: ReminderPreset
    var promptPresentedThisCycle = false

    private let scheduler: NotificationScheduler
    private static let enabledKey = "reminder.enabled"
    private static let presetKey = "reminder.preset"
    private static let dismissedKey = "reminder.dismissed"
    private static let optedInKey = "reminder.optedIn"
    private static let promptShownKey = "reminder.promptShown"
    private static let completedCountKey = "reminder.completedSessionCount"
    private static let realDeckCountKey = "reminder.realDeckSessionCount"

    init(scheduler: NotificationScheduler = NotificationSchedulerFactory.make()) {
        self.scheduler = scheduler
        isEnabled = UserDefaults.standard.bool(forKey: Self.enabledKey)
        if let raw = UserDefaults.standard.string(forKey: Self.presetKey),
           let stored = ReminderPreset(rawValue: raw) {
            preset = stored
        } else {
            preset = .evening
        }
    }

    var completedSessionCount: Int {
        UserDefaults.standard.integer(forKey: Self.completedCountKey)
    }

    func noteCompletedSession(isStarter: Bool) {
        let next = completedSessionCount + 1
        UserDefaults.standard.set(next, forKey: Self.completedCountKey)
        if !isStarter {
            let real = UserDefaults.standard.integer(forKey: Self.realDeckCountKey) + 1
            UserDefaults.standard.set(real, forKey: Self.realDeckCountKey)
        }
    }

    func shouldPrompt(saveProgressVisible: Bool, saveProgressPending: Bool) -> Bool {
        if saveProgressVisible || saveProgressPending { return false }
        if promptPresentedThisCycle { return false }
        if UserDefaults.standard.bool(forKey: Self.optedInKey) { return false }
        if UserDefaults.standard.bool(forKey: Self.dismissedKey) { return false }
        if UserDefaults.standard.bool(forKey: Self.promptShownKey) { return false }
        let completed = completedSessionCount
        let real = UserDefaults.standard.integer(forKey: Self.realDeckCountKey)
        return completed >= 2 || real >= 1
    }

    func markPromptPresented() {
        promptPresentedThisCycle = true
        UserDefaults.standard.set(true, forKey: Self.promptShownKey)
    }

    func resetCycleFlag() {
        promptPresentedThisCycle = false
    }

    func dismissPrompt() {
        UserDefaults.standard.set(true, forKey: Self.dismissedKey)
        UserDefaults.standard.set(true, forKey: Self.promptShownKey)
        promptPresentedThisCycle = true
    }

    func optIn(preset: ReminderPreset) async {
        self.preset = preset
        UserDefaults.standard.set(preset.rawValue, forKey: Self.presetKey)
        let granted = await scheduler.requestAuthorization()
        isEnabled = granted
        UserDefaults.standard.set(granted, forKey: Self.enabledKey)
        UserDefaults.standard.set(true, forKey: Self.optedInKey)
        UserDefaults.standard.set(true, forKey: Self.promptShownKey)
        promptPresentedThisCycle = true
        if granted {
            await scheduler.scheduleDailyReminder(hour: preset.hour, minute: preset.minute)
        }
    }

    func setEnabled(_ enabled: Bool) async {
        if enabled {
            let granted = await scheduler.requestAuthorization()
            isEnabled = granted
            UserDefaults.standard.set(granted, forKey: Self.enabledKey)
            if granted {
                UserDefaults.standard.set(true, forKey: Self.optedInKey)
                await scheduler.scheduleDailyReminder(hour: preset.hour, minute: preset.minute)
            }
        } else {
            isEnabled = false
            UserDefaults.standard.set(false, forKey: Self.enabledKey)
            await scheduler.cancelDailyReminder()
        }
    }

    func updatePreset(_ preset: ReminderPreset) async {
        self.preset = preset
        UserDefaults.standard.set(preset.rawValue, forKey: Self.presetKey)
        if isEnabled {
            await scheduler.scheduleDailyReminder(hour: preset.hour, minute: preset.minute)
        }
    }

    func applyRemotePreferences(_ preferences: UserPreferences) async {
        if let match = ReminderPreset.allCases.first(where: {
            $0.hour == preferences.reminderHour && $0.minute == preferences.reminderMinute
        }) {
            preset = match
            UserDefaults.standard.set(match.rawValue, forKey: Self.presetKey)
        }
        if preferences.reminderEnabled {
            if !isEnabled {
                await setEnabled(true)
            } else {
                await scheduler.scheduleDailyReminder(hour: preset.hour, minute: preset.minute)
            }
        } else if isEnabled {
            await setEnabled(false)
        }
    }
}
