// ocr-text-boxes.swift — Prints the text Apple's Vision framework finds in each image, with its position.
// Output per line: <image>\t<x-center>\t<y-center from TOP>\t<width>\t<text>   (all positions 0..1)
// Build: swiftc -O scripts/ocr-text-boxes.swift -o ~/.local/bin/ocr-text-boxes
// Usage: ocr-text-boxes <img1.jpg> [img2.jpg ...]
// Used by find-burned-subs.py. Local, no network, ~0.1 s per frame on Apple silicon.
import Foundation
import Vision
import AppKit

for path in CommandLine.arguments.dropFirst() {
    guard let img = NSImage(contentsOfFile: path),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = false
    try? VNImageRequestHandler(cgImage: cg, options: [:]).perform([req])
    for obs in req.results ?? [] {
        guard let top = obs.topCandidates(1).first, top.confidence > 0.4 else { continue }
        let b = obs.boundingBox            // origin bottom-left
        let text = top.string.replacingOccurrences(of: "\t", with: " ")
        print("\(path)\t\(String(format: "%.3f", b.midX))\t\(String(format: "%.3f", 1 - b.midY))\t\(String(format: "%.3f", b.width))\t\(text)")
    }
}
