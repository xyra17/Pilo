import Foundation
import ImageIO
import Vision

// One user-selected still image, sent by file path through a private temporary directory.
guard CommandLine.arguments.count == 2 else { exit(2) }
let url = URL(fileURLWithPath: CommandLine.arguments[1])
guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
  let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
  let w = props[kCGImagePropertyPixelWidth] as? Int,
  let h = props[kCGImagePropertyPixelHeight] as? Int,
  w > 0, h > 0, w <= 16000, h <= 16000, w * h < 45_000_000
else { exit(3) }
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["zh-Hans", "zh-Hant", "en-US"]
request.usesLanguageCorrection = true
let handler = VNImageRequestHandler(url: url)
do {
  try handler.perform([request])
  let result = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
  print(result.joined(separator: "\n"))
} catch { exit(4) }
