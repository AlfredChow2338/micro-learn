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
    @State private var photoItem: PhotosPickerItem?
    @State private var errorMessage: String?
    @State private var isUploading = false

    var body: some View {
        NavigationStack {
            ThumbZoneLayout {
                VStack(alignment: .leading, spacing: Theme.space(2)) {
                    Text("Add notes")
                        .font(.largeTitle.weight(.semibold))
                    Text("PDF, TXT, PNG, or a quick paste. Cards generate in the background.")
                        .font(.body)
                        .foregroundStyle(.secondary)
                    TextField("Optional deck title", text: $title)
                        .textFieldStyle(.roundedBorder)
                        .frame(minHeight: Theme.minTarget)
                    TextEditor(text: $pasteText)
                        .frame(minHeight: 120)
                        .padding(Theme.space(1))
                        .background(Color(.secondarySystemBackground))
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                        .overlay(alignment: .topLeading) {
                            if pasteText.isEmpty {
                                Text("Quick paste text")
                                    .foregroundStyle(.tertiary)
                                    .padding(.horizontal, Theme.space(1.5))
                                    .padding(.vertical, Theme.space(1.5))
                                    .allowsHitTesting(false)
                            }
                        }
                    if let errorMessage {
                        Text(errorMessage)
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, Theme.margin)
                .padding(.top, Theme.space(2))
            } bottom: {
                VStack(spacing: Theme.space(1)) {
                    Button("Choose PDF or TXT") {
                        Haptics.tap()
                        showImporter = true
                    }
                    .buttonStyle(PrimaryButtonStyle(filled: false))

                    PhotosPicker(selection: $photoItem, matching: .images) {
                        Text("Choose PNG from Photos")
                            .font(.headline)
                            .frame(maxWidth: .infinity, minHeight: Theme.minTarget)
                            .foregroundStyle(Color.primary)
                            .background(Color(.secondarySystemBackground))
                            .clipShape(RoundedRectangle(cornerRadius: Theme.corner, style: .continuous))
                    }

                    Button(isUploading ? "Uploading…" : "Upload paste") {
                        Task { await uploadPaste() }
                    }
                    .buttonStyle(PrimaryButtonStyle())
                    .disabled(pasteText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || isUploading)
                }
                .padding(.horizontal, Theme.margin)
                .padding(.bottom, Theme.space(2))
            }
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
            }
            .fileImporter(
                isPresented: $showImporter,
                allowedContentTypes: [.pdf, .plainText, .png],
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
        defer { isUploading = false }
        do {
            _ = try await work()
            await model.refreshDecks()
            dismiss()
        } catch {
            errorMessage = error.localizedDescription
        }
    }
}
