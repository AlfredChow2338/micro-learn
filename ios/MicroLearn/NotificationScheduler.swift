import Foundation
import UserNotifications

protocol NotificationScheduler: Sendable {
    func requestAuthorization() async -> Bool
    func scheduleDailyReminder(hour: Int, minute: Int) async
    func cancelDailyReminder() async
    func authorizationGranted() async -> Bool
}

struct SystemNotificationScheduler: NotificationScheduler {
    static let reminderIdentifier = "microlearn.daily.reminder"

    func requestAuthorization() async -> Bool {
        do {
            return try await UNUserNotificationCenter.current()
                .requestAuthorization(options: [.alert, .sound, .badge])
        } catch {
            return false
        }
    }

    func authorizationGranted() async -> Bool {
        let settings = await UNUserNotificationCenter.current().notificationSettings()
        switch settings.authorizationStatus {
        case .authorized, .provisional, .ephemeral:
            return true
        default:
            return false
        }
    }

    func scheduleDailyReminder(hour: Int, minute: Int) async {
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: [Self.reminderIdentifier])
        let content = UNMutableNotificationContent()
        content.title = "Time for a 60s round"
        content.body = "Keep your streak going with one tiny revision burst."
        content.sound = .default
        var components = DateComponents()
        components.hour = hour
        components.minute = minute
        let trigger = UNCalendarNotificationTrigger(dateMatching: components, repeats: true)
        let request = UNNotificationRequest(
            identifier: Self.reminderIdentifier,
            content: content,
            trigger: trigger
        )
        try? await center.add(request)
    }

    func cancelDailyReminder() async {
        UNUserNotificationCenter.current()
            .removePendingNotificationRequests(withIdentifiers: [Self.reminderIdentifier])
    }
}

struct NoOpNotificationScheduler: NotificationScheduler {
    func requestAuthorization() async -> Bool { true }
    func scheduleDailyReminder(hour: Int, minute: Int) async {}
    func cancelDailyReminder() async {}
    func authorizationGranted() async -> Bool { true }
}

enum NotificationSchedulerFactory {
    static func make() -> NotificationScheduler {
        if UITestRuntime.mockNotifications {
            return NoOpNotificationScheduler()
        }
        return SystemNotificationScheduler()
    }
}
