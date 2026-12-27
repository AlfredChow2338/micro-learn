import PhotosUI
import SwiftUI
import UIKit
import UniformTypeIdentifiers

struct UploadSheetView: View {
    @Environment(AppModel.self) private var model
    @EnvironmentObject private var auth: AuthManager
    @Environment(\.dismiss) private var dismiss

    @State private var title = ""
    @State private var pasteText = ""
    @State private var showImporter = false
    @State private var importerTypes: [UTType] = [.pdf, .plainText]
    @State private var photoItem: PhotosPickerItem?
    @State private var errorMessage: String?
    @State private var isUploading = false
    @State private var uploadProgress: CGFloat = 0.12
    @FocusState private var titleFocused: Bool

    var body: some View {
        NavigationStack {
            Group {
                if isUploading {
                    generatingView
                } else {
                    formView
                }
            }
            .background(DuoTheme.snow.ignoresSafeArea())
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button {
                        dismiss()
                    } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 16, weight: .bold, design: .rounded))
                            .foregroundStyle(DuoTheme.hare)
                            .frame(width: 44, height: 44)
                    }
                    .accessibilityIdentifier("upload.cancelButton")
                    .accessibilityLabel("Close")
                }
                ToolbarItem(placement: .principal) {
                    Text("Add notes")
                        .duoFont(18, weight: .heavy)
                        .foregroundStyle(DuoTheme.eel)
                }
            }
            .fileImporter(
                isPresented: $showImporter,
                allowedContentTypes: importerTypes,
                allowsMultipleSelection: false
            ) { result in
                Task { await handleFile(result) }
            }
            .onChange(of: photoItem) { _, newItem in
                Task { await handlePhoto(newItem) }
            }
        }
        .presentationDetents([.large])
    }

    private var formView: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text("Turn notes into a 60-second deck")
                    .duoFont(26, weight: .heavy)
                    .foregroundStyle(DuoTheme.eel)
                Text("PDF, TXT, PNG, or a quick paste. Cards generate in the background.")
                    .duoFont(17, weight: .medium)
                    .foregroundStyle(DuoTheme.wolf)

                DuoTextField(placeholder: "Optional deck title", text: $title, isFocused: titleFocused)
                    .focused($titleFocused)

                HStack(spacing: 12) {
                    pickerTile(title: "PDF", systemName: "doc.richtext.fill", fill: DuoTheme.cardinalRed, lip: DuoTheme.cardinalRedLip) {
                        importerTypes = [.pdf]
                        showImporter = true
                    }
                    pickerTile(title: "TXT", systemName: "doc.text.fill", fill: DuoTheme.macawBlue, lip: DuoTheme.macawBlueLip) {
                        importerTypes = [.plainText]
                        showImporter = true
                    }
                    PhotosPicker(selection: $photoItem, matching: .images) {
                        pickerTileLabel(title: "PNG", systemName: "photo.fill", fill: DuoTheme.beetlePurple, lip: DuoTheme.beetlePurpleLip)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Choose PNG from Photos")
                    .accessibilityIdentifier("upload.png")
                }

                VStack(alignment: .leading, spacing: 8) {
                    Text("Or paste text")
                        .duoFont(15, weight: .bold)
                        .foregroundStyle(DuoTheme.wolf)
                    ZStack(alignment: .topLeading) {
                        TextEditor(text: $pasteText)
                            .duoFont(17, weight: .medium)
                            .foregroundStyle(DuoTheme.eel)
                            .scrollContentBackground(.hidden)
                            .frame(minHeight: 140)
                            .padding(10)
                            .accessibilityIdentifier("upload.pasteEditor")
                        if pasteText.isEmpty {
                            Text("Paste lecture notes, a summary, or a definition list")
                                .duoFont(17, weight: .medium)
                                .foregroundStyle(DuoTheme.hare)
                                .padding(.horizontal, 16)
                                .padding(.vertical, 18)
                                .allowsHitTesting(false)
                        }
                    }
                    .background(DuoTheme.polar)
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                    .overlay {
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .stroke(DuoTheme.swan, lineWidth: 2)
                    }
                }

                if let errorMessage {
                    Text(errorMessage)
                        .duoFont(14, weight: .semibold)
                        .foregroundStyle(DuoTheme.cardinalRedText)
                        .accessibilityIdentifier("upload.error")
                }

                Button("Upload paste") {
                    Task { @MainActor in
                        await uploadPaste()
                    }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))
                .disabled(pasteText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || isUploading)
                .accessibilityIdentifier("upload.submitButton")
                .accessibilityLabel("Upload paste")

                Button("Cancel") {
                    dismiss()
                }
                .duoFont(16, weight: .heavy)
                .foregroundStyle(DuoTheme.macawBlue)
                .frame(maxWidth: .infinity)
                .accessibilityIdentifier("upload.cancelButton")
                .accessibilityLabel("Cancel upload")
            }
            .padding(DuoTheme.margin)
        }
        .scrollDismissesKeyboard(.interactively)
    }

    private var generatingView: some View {
        VStack(spacing: 20) {
            Spacer()
            DuoIconBadge(systemName: "sparkles", fill: DuoTheme.featherGreen, lip: DuoTheme.featherGreenLip)
            Text("Building your deck")
                .duoFont(26, weight: .heavy)
                .foregroundStyle(DuoTheme.eel)
            Text("Extracting notes and writing revision cards.")
                .duoFont(17, weight: .medium)
                .foregroundStyle(DuoTheme.wolf)
                .multilineTextAlignment(.center)
            DuoProgressBar(progress: uploadProgress)
                .padding(.horizontal, 24)
            Button("Cancel") {
                dismiss()
            }
            .duoFont(16, weight: .heavy)
            .foregroundStyle(DuoTheme.macawBlue)
            .accessibilityIdentifier("upload.cancelButton")
            .accessibilityLabel("Cancel upload")
            Spacer()
        }
        .padding(DuoTheme.margin)
        .task {
            await animateProgress()
        }
    }

    private func pickerTile(
        title: String,
        systemName: String,
        fill: Color,
        lip: Color,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: {
            Haptics.select()
            action()
        }) {
            pickerTileLabel(title: title, systemName: systemName, fill: fill, lip: lip)
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Choose \(title)")
        .accessibilityIdentifier("upload.\(title.lowercased())")
    }

    private func pickerTileLabel(title: String, systemName: String, fill: Color, lip: Color) -> some View {
        VStack(spacing: 10) {
            DuoIconBadge(systemName: systemName, fill: fill, lip: lip)
            Text(title)
                .duoFont(15, weight: .heavy)
                .foregroundStyle(DuoTheme.eel)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 16)
        .background {
            ZStack(alignment: .bottom) {
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(DuoTheme.swan)
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(DuoTheme.snow)
                    .padding(.bottom, 2)
            }
        }
        .overlay {
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .stroke(DuoTheme.swan, lineWidth: 2)
                .padding(.bottom, 2)
        }
    }

    private func handleFile(_ result: Result<[URL], Error>) async {
        switch result {
        case .failure(let error):
            errorMessage = error.localizedDescription
        case .success(let urls):
            guard let url = urls.first else { return }
            await upload {
                try await model.api.uploadFile(fileURL: url, title: optionalTitle)
            }
        }
    }

    private func handlePhoto(_ item: PhotosPickerItem?) async {
        guard let item else { return }
        do {
            guard let data = try await item.loadTransferable(type: Data.self),
                  let image = UIImage(data: data),
                  let png = image.pngData() else {
                errorMessage = "Could not read the selected photo as PNG."
                return
            }
            await upload {
                try await model.api.uploadPNG(data: png, title: optionalTitle)
            }
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    private func uploadPaste() async {
        await upload {
            try await model.api.uploadPaste(text: pasteText, title: optionalTitle)
        }
    }

    private var optionalTitle: String? {
        let trimmed = title.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? nil : trimmed
    }

    private func upload(_ work: () async throws -> Deck) async {
        isUploading = true
        uploadProgress = 0.18
        defer { isUploading = false }
        do {
            try await withTimeout(seconds: 8) {
                await auth.establishGuestSession()
            }
            if !auth.hasAccessToken {
                await auth.establishGuestSession()
            }
            if !auth.hasAccessToken {
                throw APIClientError.transport(
                    NSError(
                        domain: "MicroLearn",
                        code: -1009,
                        userInfo: [NSLocalizedDescriptionKey: "You're offline. Reconnect and try uploading again."]
                    )
                )
            }
            _ = try await work()
            uploadProgress = 1
            await model.refreshDecks()
            model.noteUploadedRealDeck(isGuest: auth.isGuest)
            model.analytics.track(.uploadSucceeded)
            try? await Task.sleep(for: .milliseconds(450))
            dismiss()
        } catch {
            model.analytics.track(.uploadFailed, properties: ["reason": error.localizedDescription])
            errorMessage = error.localizedDescription
        }
    }

    private func withTimeout(seconds: Double, work: @escaping @MainActor () async -> Void) async throws {
        let timeoutError = APIClientError.transport(
            NSError(
                domain: "MicroLearn",
                code: -1001,
                userInfo: [NSLocalizedDescriptionKey: "The study server took too long. You can cancel and retry."]
            )
        )
        let gate = TimeoutGate()
        try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<Void, Error>) in
            let timerTask = Task {
                do {
                    try await Task.sleep(for: .seconds(seconds))
                    gate.finish(.failure(timeoutError), continuation: continuation)
                } catch {
                    // The timer is cancelled after the guest session finishes.
                }
            }
            Task { @MainActor in
                await work()
                timerTask.cancel()
                gate.finish(.success(()), continuation: continuation)
            }
        }
    }

    private func animateProgress() async {
        while isUploading && uploadProgress < 0.86 {
            try? await Task.sleep(for: .milliseconds(280))
            if isUploading {
                uploadProgress = min(uploadProgress + 0.08, 0.86)
            }
        }
    }
}

private final class TimeoutGate: @unchecked Sendable {
    private let lock = NSLock()
    private var finished = false

    func finish(_ result: Result<Void, Error>, continuation: CheckedContinuation<Void, Error>) {
        lock.lock()
        defer { lock.unlock() }
        guard !finished else { return }
        finished = true
        continuation.resume(with: result)
    }
}

#Preview("Upload") {
    UploadSheetView()
        .environment(AppModel())
        .environmentObject(AuthManager())
}
