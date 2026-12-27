import SwiftUI

struct ReminderOptInView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var selected: ReminderPreset = .evening

    var body: some View {
        VStack(spacing: 18) {
            Capsule()
                .fill(DuoTheme.swan)
                .frame(width: 44, height: 5)
                .padding(.top, 10)

            DuoIconBadge(
                systemName: "bell.badge.fill",
                fill: DuoTheme.beeGold,
                lip: DuoTheme.beeGoldLip,
                size: 64
            )

            Text("Keep your streak alive")
                .duoFont(26, weight: .heavy)
                .foregroundStyle(DuoTheme.eel)
                .multilineTextAlignment(.center)

            Text("A tiny 60-second nudge at commute time. You can change or turn this off later in Settings.")
                .duoFont(16, weight: .medium)
                .foregroundStyle(DuoTheme.wolf)
                .multilineTextAlignment(.center)

            VStack(spacing: 10) {
                ForEach(ReminderPreset.allCases) { preset in
                    Button {
                        Haptics.select()
                        selected = preset
                    } label: {
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(preset.title)
                                    .duoFont(16, weight: .heavy)
                                    .foregroundStyle(DuoTheme.eel)
                                Text(preset.timeLabel)
                                    .duoFont(13, weight: .semibold)
                                    .foregroundStyle(DuoTheme.wolf)
                            }
                            Spacer()
                            Image(systemName: selected == preset ? "checkmark.circle.fill" : "circle")
                                .font(.system(size: 22, weight: .bold, design: .rounded))
                                .foregroundStyle(selected == preset ? DuoTheme.featherGreen : DuoTheme.hare)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 12)
                        .background(selected == preset ? DuoTheme.featherGreenSoft : DuoTheme.polar)
                        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier(preset.accessibilityIdentifier)
                    .accessibilityLabel("\(preset.title) \(preset.timeLabel)")
                }
            }

            Button("Enable reminder") {
                Task {
                    await model.reminderManager.optIn(preset: selected)
                    model.showReminderPrompt = false
                    dismiss()
                }
            }
            .buttonStyle(DuoButtonStyle(kind: .primary))
            .accessibilityIdentifier("reminder.enableButton")
            .accessibilityLabel("Enable reminder")

            Button("Skip") {
                model.reminderManager.dismissPrompt()
                model.showReminderPrompt = false
                dismiss()
            }
            .duoFont(16, weight: .heavy)
            .foregroundStyle(DuoTheme.macawBlue)
            .accessibilityIdentifier("reminder.skipButton")
            .accessibilityLabel("Skip reminder")
            .padding(.bottom, 8)
        }
        .padding(.horizontal, DuoTheme.margin)
        .padding(.bottom, 16)
        .background(DuoTheme.snow.ignoresSafeArea())
        .accessibilityIdentifier("reminder.optInSheet")
        .onAppear {
            selected = model.reminderManager.preset
            model.reminderManager.markPromptPresented()
        }
    }
}

#Preview("Reminder opt-in") {
    ReminderOptInView()
        .environment(AppModel())
}
