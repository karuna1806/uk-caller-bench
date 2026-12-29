// The speech recogniser built into macOS 26, as a small helper program.
//
// Start it with a locale, such as en-GB. Then send one request per line on standard input:
//   {"wav": "/path/to/clip.wav", "hints": ["Catherine Reid"]}
// and it answers with one line:
//   {"text": "It's Catherine Reid."}
// Everything runs on this Mac. No sound is uploaded.

import AVFoundation
import Foundation
import Speech

struct Request: Decodable {
    let wav: String
    let hints: [String]?
}

struct Answer: Encodable {
    var text: String?
    var error: String?
}

@main
struct AppleEars {
    static func hear(_ request: Request, locale: Locale) async throws -> String {
        let transcriber = SpeechTranscriber(locale: locale, preset: .transcription)
        let analyzer = SpeechAnalyzer(modules: [transcriber])
        if let hints = request.hints, !hints.isEmpty {
            let context = AnalysisContext()
            context.contextualStrings[.general] = hints
            try await analyzer.setContext(context)
        }
        let file = try AVAudioFile(forReading: URL(fileURLWithPath: request.wav))
        async let text = transcriber.results.reduce(into: "") { $0 += String($1.text.characters) }
        if let end = try await analyzer.analyzeSequence(from: file) {
            try await analyzer.finalizeAndFinish(through: end)
        } else {
            await analyzer.cancelAndFinishNow()
        }
        return try await text
    }

    static func main() async {
        let wanted = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "en-GB"
        let installed = await SpeechTranscriber.installedLocales
        let locale = installed.first { $0.identifier(.bcp47) == wanted }
        let encoder = JSONEncoder()
        while let line = readLine() {
            var answer = Answer()
            do {
                guard let locale else {
                    throw NSError(domain: "ukcb", code: 1, userInfo: [
                        NSLocalizedDescriptionKey: "\(wanted) speech is not installed on this Mac"
                    ])
                }
                let request = try JSONDecoder().decode(Request.self, from: Data(line.utf8))
                answer.text = try await hear(request, locale: locale)
            } catch {
                answer.error = error.localizedDescription
            }
            let json = (try? encoder.encode(answer)) ?? Data("{\"error\":\"encoding\"}".utf8)
            FileHandle.standardOutput.write(json + Data("\n".utf8))
        }
    }
}
