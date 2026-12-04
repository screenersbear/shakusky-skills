// Shot sizes for "Make Highlight Reel": how big the person is in frame (the face and body heights
// the subject tracker records, Tracking.swift), so a reel can mix close-ups, medium shots and wides.

import AppKit
import AVFoundation
import Vision

enum ShotSize: Int, CaseIterable {
    case close, medium, wide, nobody
    var name: String { ["close-up", "medium", "wide", "no one"][rawValue] }
}

/// Close-up: a big face (head and shoulders). Wide: someone seen head to toe, or a small face.
/// Medium: in between (waist or knees up), or someone filling the frame with their back turned.
/// Nobody: no one in shot (details, scenery). Calibrated on 4K Fuji footage of a shoot, where a
/// close-up's face is 0.26-0.5 of the frame height and a seated waist-up shot's 0.13-0.19.
func shotSize(_ s: TrackSample, _ st: Settings) -> ShotSize {
    if s.face >= st.sizeCloseFace { return .close }
    if s.body > 0 && !s.cut { return .wide }
    if s.face >= st.sizeWideFace { return .medium }
    if s.face > 0 { return .wide }
    if s.body > 0 { return s.cut && s.body >= 0.6 ? .medium : .wide }
    return .nobody
}

/// The size most of a stretch has (the nearest sample for a stretch too short to hold one).
func shotSize(_ samples: [TrackSample], _ a: Double, _ b: Double, _ st: Settings) -> ShotSize? {
    guard !samples.isEmpty else { return nil }
    var inside = samples.filter { $0.t >= a && $0.t < b }
    if inside.isEmpty, let near = samples.min(by: { abs($0.t - (a + b) / 2) < abs($1.t - (a + b) / 2) }) { inside = [near] }
    var counts = [Int](repeating: 0, count: ShotSize.allCases.count)
    for s in inside { counts[shotSize(s, st).rawValue] += 1 }
    return ShotSize(rawValue: counts.indices.max { counts[$0] < counts[$1] }!)
}

// MARK: Calibration (debug)

/// Contact sheet for checking the sizes by eye: a frame every `every` seconds of each clip,
/// labelled with its size and the face / body heights.
func sizeSheet(_ outPath: String, every: Double, _ paths: [String]) {
    let st = Settings.load()
    var cells: [(String, Double, String)] = []
    for path in paths {
        guard let samples = (try? cachedTrack(path, aspect: 0.5625, progress: { _ in }))?.samples else { continue }
        var next = 0.0
        for s in samples where s.t + 0.001 >= next {
            next = s.t + every
            let clip = String(((path as NSString).lastPathComponent as NSString).deletingPathExtension.suffix(4))
            cells.append((path, s.t, String(format: "%@ %.0fs %@ f%.2f b%.2f%@", clip, s.t, shotSize(s, st).name,
                                            s.face, s.body, s.cut ? "c" : "")))
        }
    }
    let tw = 192, th = 108, cols = 10
    let rows = (cells.count + cols - 1) / cols
    let width = cols * (tw + 4), height = rows * (th + 18)
    let ctx = CGContext(data: nil, width: width, height: max(1, height), bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
    ctx.setFillColor(NSColor.white.cgColor)
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    let font = [NSAttributedString.Key.font: NSFont.systemFont(ofSize: 10)]
    var generators: [String: AVAssetImageGenerator] = [:]
    for (n, cell) in cells.enumerated() {
        let x = (n % cols) * (tw + 4), y = height - (n / cols + 1) * (th + 18)
        let gen = generators[cell.0] ?? {
            let g = AVAssetImageGenerator(asset: AVURLAsset(url: URL(fileURLWithPath: cell.0)))
            g.maximumSize = CGSize(width: tw * 2, height: th * 2)
            g.appliesPreferredTrackTransform = true
            return g
        }()
        generators[cell.0] = gen
        if let img = try? gen.copyCGImage(at: CMTime(seconds: cell.1, preferredTimescale: 600), actualTime: nil) {
            ctx.draw(img, in: CGRect(x: x, y: y + 16, width: tw, height: th))
        }
        cell.2.draw(at: NSPoint(x: x + 2, y: y + 2), withAttributes: font)
    }
    let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.jpeg" as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
    CGImageDestinationFinalize(dest)
}
