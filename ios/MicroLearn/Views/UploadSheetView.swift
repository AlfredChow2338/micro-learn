import PhotosUI
import SwiftUI
import UIKit
import UniformTypeIdentifiers

struct UploadSheetView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    @State private var title = ""
    @State private var pasteText = ""
    @State private var showImporter = false
    @State private var importerTypes: [UTType] = [.pdf, .plainText]
    @State private var photoItem: PhotosPickerItem?
    @State private var errorMessage: String?
    @State private var isUploading = false
    @State private var uploadProgress: CGFloat = 0.12

    var body: some View {
        NavigationStack {
            Group {
                if isUploading {
                    generatingView
                } else {
                    formView
                }
            }
            .background(DuoTheme.background.ignoresSafeArea())
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button {
                        dismiss()
                    } label: {
                        Image(systemName: "xmark")
                            .font(.system(size: 16, weight: .bold, design: .rounded))
                            .foregroundStyle(DuoTheme.secondaryText)
                    }
                    .disabled(isUploading)
                    .accessibilityLabel("Close")
                }
                ToolbarItem(placement: .principal) {
                    Text("Add notes")
                        .font(DuoTheme.rounded(18, weight: .heavy))
                        .foregroundStyle(DuoTheme.eelInk)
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
        .interactiveDismissDisabled(isUploading)
    }

    private var formView: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text("Turn notes into a 60-second deck")
                    .font(DuoTheme.headingFont)
                    .foregroundStyle(DuoTheme.eelInk)
                Text("PDF, TXT, PNG, or a quick paste. Cards generate in the background.")
                    .font(DuoTheme.bodyFont)
                    .foregroundStyle(DuoTheme.secondaryText)

                DuoTextField(placeholder: "Optional deck title", text: $title)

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
                        pickerTileLabel(title: "PNG", systemName: "photo.fill", fill: DuoTheme.conceptPurple, lip: DuoTheme.conceptPurpleLip)
                    }
                    .buttonStyle(.plain)
                }

                VStack(alignment: .leading, spacing: 8) {
                    Text("Or paste text")
                        .font(DuoTheme.rounded(15, weight: .bold))
                        .foregroundStyle(DuoTheme.secondaryText)
                    ZStack(alignment: .topLeading) {
                        TextEditor(text: $pasteText)
                            .font(DuoTheme.bodyFont)
                            .foregroundStyle(DuoTheme.eelInk)
                            .scrollContentBackground(.hidden)
                            .frame(minHeight: 140)
                            .padding(10)
                        if pasteText.isEmpty {
                            Text("Paste lecture notes, a summary, or a definition list")
                                .font(DuoTheme.bodyFont)
                                .foregroundStyle(DuoTheme.disabledText)
                                .padding(.horizontal, 16)
                                .padding(.vertical, 18)
                                .allowsHitTesting(false)
                        }
                    }
                    .background {
                        ZStack(alignment: .bottom) {
                            RoundedRectangle(cornerRadius: 16, style: .continuous)
                                .fill(DuoTheme.borderGray)
                            RoundedRectangle(cornerRadius: 16, style: .continuous)
                                .fill(DuoTheme.cardSurface)
                                .padding(.bottom, DuoTheme.tileLip)
                        }
                    }
                    .overlay {
                        RoundedRectangle(cornerRadius: 16, style: .continuous)
                            .stroke(DuoTheme.borderGray, lineWidth: 2)
                            .padding(.bottom, DuoTheme.tileLip)
                    }
                }

                if let errorMessage {
                    Text(errorMessage)
                        .font(DuoTheme.rounded(14, weight: .semibold))
                        .foregroundStyle(DuoTheme.cardinalRedLip)
                }

                Button("Upload paste") {
                    Task { await uploadPaste() }
                }
                .buttonStyle(DuoButtonStyle(kind: .primary))
                .disabled(pasteText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || isUploading)
            }
            .padding(DuoTheme.margin)
        }
    }

    private var generatingView: some View {
        VStack(spacing: 20) {
            Spacer()
            DuoIconBadge(systemName: "sparkles", fill: DuoTheme.featherGreen, lip: DuoTheme.featherGreenLip)
            Text("Building your deck")
                .font(DuoTheme.headingFont)
                .foregroundStyle(DuoTheme.eelInk)
            Text("Extracting notes and writing revision cards.")
                .font(DuoTheme.bodyFont)
                .foregroundStyle(DuoTheme.secondaryText)
                .multilineTextAlignment(.center)
            DuoProgressBar(progress: uploadProgress)
                .padding(.horizontal, 24)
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
            Haptics.tap()
            action()
        }) {
            pickerTileLabel(title: title, systemName: systemName, fill: fill, lip: lip)
        }
        .buttonStyle(.plain)
    }

    private func pickerTileLabel(title: String, systemName: String, fill: Color, lip: Color) -> some View {
        VStack(spacing: 10) {
            DuoIconBadge(systemName: systemName, fill: fill, lip: lip)
            Text(title)
                .font(DuoTheme.rounded(15, weight: .heavy))
                .foregroundStyle(DuoTheme.eelInk)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 16)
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
            _ = try await work()
            uploadProgress = 1
            await model.refreshDecks()
            try? await Task.sleep(for: .milliseconds(450))
            dismiss()
        } catch {
            errorMessage = error.localizedDescription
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
