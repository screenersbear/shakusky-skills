// Subject tracking for "Make Vertical Timeline": finds where the subject is in each clip with
// Apple's Vision (people and faces first, then the most eye-catching area) and turns that into
// a smooth left-right camera path for a vertical crop.

import AppKit
import AVFoundation
import Vision

let trackVersion = "t3"
let trackSamplesPerSecond = 4.0

struct TrackSample {
    var t: Double
    var x: Double?        // subject centre, 0 = left edge of the frame, 1 = right edge
    var kind: String      // "person", "face", "group", "salient" or "none"
    // How big the person is in frame, for shot sizes (ShotSize.swift), as fractions of the frame height:
    var face = 0.0        // the tallest face (0 = no face found)
    var body = 0.0        // the tallest person (0 = nobody)
    var cut = false       // that person runs off the bottom of the frame (not seen head to toe)
}

struct Track {
    var duration: Double
    var width: Double, height: Double   // as displayed (rotation applied)
    var samples: [TrackSample]
}

/// Share of the source frame's width a centred crop of `aspect` (width / height) keeps.
func cropWidth(_ track: Track, aspect: Double) -> Double {
    min(1, aspect / (track.width / track.height))
}

func orientation(_ t: CGAffineTransform) -> CGImagePropertyOrientation {
    switch (t.a, t.b, t.c, t.d) {
    case (0, 1, -1, 0): return .right
    case (0, -1, 1, 0): return .left
    case (-1, 0, 0, -1): return .down
    default: return .up
    }
}

/// Where the subject is in one frame. `previous` keeps the choice steady when several people are in shot.
private func locate(_ pb: CVPixelBuffer, _ orient: CGImagePropertyOrientation, crop: Double,
                    previous: Double?) -> (Double?, String, (face: Double, body: Double, cut: Bool)) {
    let handler = VNImageRequestHandler(cvPixelBuffer: pb, orientation: orient)
    let humans = VNDetectHumanRectanglesRequest()
    humans.upperBodyOnly = false
    let faces = VNDetectFaceRectanglesRequest()
    try? handler.perform([humans, faces])
    let faceResults = (faces.results ?? []).filter { $0.confidence > 0.5 }
    // Boxes are fractions of the frame, measured from the bottom left.
    let tallest = (humans.results ?? []).filter { $0.confidence > 0.5 }.max { $0.boundingBox.height < $1.boundingBox.height }
    let size = (face: faceResults.map { Double($0.boundingBox.height) }.max() ?? 0, body: Double(tallest?.boundingBox.height ?? 0),
                cut: (tallest?.boundingBox.minY ?? 1) < 0.02)
    // Face quality is high for a sharp face turned to the camera: the person being filmed,
    // rather than someone in profile working on them (makeup artist, stylist).
    let quality = VNDetectFaceCaptureQualityRequest()
    quality.inputFaceObservations = faceResults
    if !faceResults.isEmpty { try? handler.perform([quality]) }
    let faceQuality = (quality.results ?? []).map { Double($0.faceCaptureQuality ?? 0.3) }
    let faceBoxes = faceResults.map { $0.boundingBox }

    struct Candidate { var x: Double; var box: CGRect; var weight: Double; var face: Bool }
    func faceBoost(_ i: Int) -> Double { 0.5 + 2 * (i < faceQuality.count ? faceQuality[i] : 0.3) }
    var used = Set<Int>()
    var candidates: [Candidate] = []
    for person in (humans.results ?? []) where person.confidence > 0.5 {
        let box = person.boundingBox
        // Frame on the face when there is one: that's what has to stay in shot.
        let face = faceBoxes.enumerated().first { box.contains(CGPoint(x: $0.element.midX, y: $0.element.midY)) }
        if let face { used.insert(face.offset) }
        let x = Double(face?.element.midX ?? box.midX)
        let weight = Double(box.width * box.height) * (face.map { faceBoost($0.offset) } ?? 0.8)
        candidates.append(Candidate(x: x, box: box, weight: weight, face: face != nil))
    }
    // Faces the body detector missed (tight close-ups).
    for (i, face) in faceBoxes.enumerated() where !used.contains(i) {
        candidates.append(Candidate(x: Double(face.midX), box: face, weight: Double(face.width * face.height) * 4 * faceBoost(i), face: true))
    }
    if !candidates.isEmpty {
        // Stick with whoever was being followed: someone else has to be much more prominent to take over.
        if let previous {
            for i in candidates.indices { candidates[i].weight *= max(0.15, 1 - abs(candidates[i].x - previous) * 3) }
        }
        candidates.sort { $0.weight > $1.weight }
        let main = candidates[0]
        // Two people who fit in the crop together get framed together.
        if candidates.count > 1, candidates[1].weight >= 0.3 * main.weight {
            let left = min(main.box.minX, candidates[1].box.minX), right = max(main.box.maxX, candidates[1].box.maxX)
            if Double(right - left) <= crop * 0.9 { return (Double((left + right) / 2), "group", size) }
        }
        return (main.x, main.face ? "face" : "person", size)
    }
    // Nobody in shot: aim at whatever stands out most.
    let saliency = VNGenerateAttentionBasedSaliencyImageRequest()
    try? handler.perform([saliency])
    if let object = (saliency.results?.first?.salientObjects ?? []).max(by: { $0.confidence * Float($0.boundingBox.width * $0.boundingBox.height) < $1.confidence * Float($1.boundingBox.width * $1.boundingBox.height) }) {
        return (Double(object.boundingBox.midX), "salient", size)
    }
    return (nil, "none", size)
}

func trackSubject(_ path: String, aspect: Double, progress: (Double) -> Void) throws -> Track {
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    guard let videoTrack = try wait({ try await asset.loadTracks(withMediaType: .video) }).first else {
        throw Failure("no video in this file")
    }
    let duration = try wait { try await asset.load(.duration) }.seconds
    let natural = try wait { try await videoTrack.load(.naturalSize) }
    let transform = try wait { try await videoTrack.load(.preferredTransform) }
    let orient = orientation(transform)
    let sideways = orient == .left || orient == .right
    var track = Track(duration: duration, width: Double(sideways ? natural.height : natural.width),
                      height: Double(sideways ? natural.width : natural.height), samples: [])
    let crop = cropWidth(track, aspect: aspect)

    // Vision works fine on small frames; 960 wide keeps it quick.
    let scale = min(1, 960 / Double(natural.width))
    let reader = try AVAssetReader(asset: asset)
    let output = AVAssetReaderTrackOutput(track: videoTrack, outputSettings: [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
        kCVPixelBufferWidthKey as String: Int(Double(natural.width) * scale),
        kCVPixelBufferHeightKey as String: Int(Double(natural.height) * scale),
    ])
    output.alwaysCopiesSampleData = false
    reader.add(output)
    guard reader.startReading() else { throw Failure(reader.error?.localizedDescription ?? "can't read this file") }

    var next = 0.0
    var previous: Double? = nil
    while let sb = output.copyNextSampleBuffer() {
        let t = CMSampleBufferGetPresentationTimeStamp(sb).seconds
        guard t + 0.001 >= next, let pb = CMSampleBufferGetImageBuffer(sb) else { continue }
        next = t + 1 / trackSamplesPerSecond
        let (x, kind, size) = locate(pb, orient, crop: crop, previous: previous)
        if let x { previous = x }
        track.samples.append(TrackSample(t: t, x: x, kind: kind, face: size.face, body: size.body, cut: size.cut))
        if duration > 0 { progress(min(1, t / duration)) }
    }
    // A damaged frame just ends tracking early; the path holds its last position from there.
    if track.samples.isEmpty { throw Failure("no frames could be read") }
    return track
}

// MARK: Cache

private func trackCacheFile(_ path: String) -> String? {
    guard let attrs = try? FileManager.default.attributesOfItem(atPath: path),
          let size = attrs[.size] as? NSNumber, let date = attrs[.modificationDate] as? Date else { return nil }
    let key = "\(trackVersion)|\(path)|\(size)|\(date.timeIntervalSince1970)"
    var hash: UInt64 = 0xcbf29ce484222325
    for b in key.utf8 { hash = (hash ^ UInt64(b)) &* 0x100000001b3 }
    return (cacheDir as NSString).appendingPathComponent(String(format: "track-%016llx.tsv", hash))
}

func cachedTrack(_ path: String, aspect: Double, progress: (Double) -> Void) throws -> Track {
    let file = trackCacheFile(path)
    if let file, let text = try? String(contentsOfFile: file, encoding: .utf8) {
        let lines = text.split(separator: "\n")
        let head = lines.first?.split(separator: "\t").compactMap { Double($0) } ?? []
        if head.count == 3 {
            var track = Track(duration: head[0], width: head[1], height: head[2], samples: [])
            for line in lines.dropFirst() {
                let p = line.split(separator: "\t", omittingEmptySubsequences: false)
                if p.count == 6, let t = Double(p[0]) {
                    track.samples.append(TrackSample(t: t, x: Double(p[1]), kind: String(p[2]), face: Double(p[3]) ?? 0,
                                                     body: Double(p[4]) ?? 0, cut: p[5] == "1"))
                }
            }
            if !track.samples.isEmpty { return track }
        }
    }
    let track = try trackSubject(path, aspect: aspect, progress: progress)
    if let file {
        try? FileManager.default.createDirectory(atPath: cacheDir, withIntermediateDirectories: true)
        var out = "\(track.duration)\t\(track.width)\t\(track.height)\n"
        for s in track.samples {
            out += "\(s.t)\t\(s.x.map { String(format: "%.4f", $0) } ?? "")\t\(s.kind)\t"
                + String(format: "%.4f\t%.4f\t%d\n", s.face, s.body, s.cut ? 1 : 0)
        }
        try? out.write(toFile: file, atomically: true, encoding: .utf8)
    }
    return track
}

// MARK: Camera path

private func gaussianSmooth(_ v: [Double], sigma: Double) -> [Double] {
    guard sigma > 0, v.count > 2 else { return v }
    let radius = Int(ceil(sigma * 3))
    let weights = (-radius...radius).map { exp(-Double($0 * $0) / (2 * sigma * sigma)) }
    return v.indices.map { i in
        var sum = 0.0, total = 0.0
        for (k, w) in weights.enumerated() {
            let j = min(max(i + k - radius, 0), v.count - 1)
            sum += v[j] * w
            total += w
        }
        return sum / total
    }
}

/// Moves only once the subject drifts more than `zone` from where the camera points,
/// so small movements don't make the frame wobble.
private func deadZone(_ v: [Double], zone: Double) -> [Double] {
    var p = v.first ?? 0.5
    return v.map { x in
        let d = x - p
        if abs(d) > zone { p += d - (d > 0 ? zone : -zone) }
        return p
    }
}

/// Smooth left-right camera path, as (seconds, crop centre 0-1 of the frame width) keyframes.
func cameraPath(_ track: Track, aspect: Double) -> [(Double, Double)] {
    let crop = cropWidth(track, aspect: aspect)
    let s = track.samples
    guard crop < 0.999, !s.isEmpty else { return [(0, 0.5)] }
    var xs = s.map { $0.x }
    // Brief jumps to someone else (the subject turned away for a moment) count as not found:
    // anything far from the median of the surrounding four seconds is dropped. Steady movement
    // across the frame is never dropped, since there the median is the sample itself.
    let half = Int(2 * trackSamplesPerSecond)
    let raw = xs
    for i in xs.indices {
        let window = raw[max(0, i - half)...min(raw.count - 1, i + half)].compactMap { $0 }.sorted()
        if let x = raw[i], !window.isEmpty, abs(x - window[window.count / 2]) > 0.6 * crop { xs[i] = nil }
    }
    // Fill frames where nobody was found from their neighbours (or hold the nearest one).
    let known = xs.indices.filter { xs[$0] != nil }
    if known.isEmpty { return [(0, 0.5)] }
    for i in xs.indices where xs[i] == nil {
        let before = known.last { $0 < i }, after = known.first { $0 > i }
        switch (before, after) {
        case let (b?, a?): xs[i] = xs[b]! + (xs[a]! - xs[b]!) * Double(i - b) / Double(a - b)
        case let (b?, nil): xs[i] = xs[b]
        case let (nil, a?): xs[i] = xs[a]
        default: break
        }
    }
    let lo = crop / 2, hi = 1 - crop / 2
    var path = xs.map { min(hi, max(lo, $0!)) }
    let perSecond = trackSamplesPerSecond
    path = gaussianSmooth(path, sigma: 0.5 * perSecond)
    // Dead zone run both ways and averaged, so the camera neither lags behind nor jumps ahead.
    let zone = 0.12 * crop
    let forward = deadZone(path, zone: zone)
    let backward = Array(deadZone(path.reversed(), zone: zone).reversed())
    path = zip(forward, backward).map { ($0 + $1) / 2 }
    path = gaussianSmooth(path, sigma: 0.75 * perSecond).map { min(hi, max(lo, $0)) }

    // Keep only the keyframes that matter (straight stretches need just their ends).
    var keys = [0]
    for i in 1..<max(1, path.count - 1) {
        let a = keys.last!, b = i + 1
        let expected = path[a] + (path[b] - path[a]) * Double(i - a) / Double(b - a)
        if abs(path[i] - expected) > 0.002 { keys.append(i) }
    }
    if path.count > 1 { keys.append(path.count - 1) }
    return keys.map { (s[$0].t, path[$0]) }
}

// MARK: Commands

/// Tracks each clip in a job file and writes its camera path for the Resolve script.
/// Job lines: id <tab> path; aspect is the vertical frame's width / height.
func trackJob(jobPath: String, resultPath: String, aspect: Double, ui: Bool) {
    guard let job = try? String(contentsOfFile: jobPath, encoding: .utf8) else {
        FileHandle.standardError.write("can't read \(jobPath)\n".data(using: .utf8)!)
        exit(1)
    }
    let items = job.split(separator: "\n").compactMap { line -> (String, String)? in
        let p = line.split(separator: "\t", maxSplits: 1)
        return p.count == 2 ? (String(p[0]), String(p[1])) : nil
    }
    if ui { NSApplication.shared.setActivationPolicy(.accessory) }
    let window: ProgressWindow? = ui ? ProgressWindow() : nil
    window?.title.stringValue = "Finding the subject in each clip…"
    window?.panel.title = "Make Vertical Timeline"

    let work = {
        var out = ""
        for (index, (id, path)) in items.enumerated() {
            if window?.cancelled == true { exit(2) }
            let name = (path as NSString).lastPathComponent
            print("Tracking \(index + 1) of \(items.count): \(name)")
            fflush(stdout)
            let update = { (part: Double) in
                guard let window else { return }
                DispatchQueue.main.async {
                    if !window.cancelled { window.detail.stringValue = "Clip \(index + 1) of \(items.count): \(name)" }
                    window.bar.doubleValue = (Double(index) + part) / Double(items.count)
                }
            }
            update(0)
            guard FileManager.default.fileExists(atPath: path) else {
                out += "\(id)\tERROR\tfile not found (is the drive plugged in?)\n"
                continue
            }
            do {
                let track = try cachedTrack(path, aspect: aspect) { part in
                    if window?.cancelled == true { exit(2) }
                    update(part)
                }
                var kinds: [String: Int] = [:]
                for s in track.samples { kinds[s.kind, default: 0] += 1 }
                out += "\(id)\tOK\t\(track.duration)\t\(Int(track.width))\t\(Int(track.height))\t"
                    + kinds.sorted { $0.key < $1.key }.map { "\($0.key) \($0.value)" }.joined(separator: ", ") + "\n"
                out += "\(id)\tPATH\t" + cameraPath(track, aspect: aspect)
                    .map { String(format: "%.3f:%.4f", $0.0, $0.1) }.joined(separator: " ") + "\n"
            } catch {
                let message = (error as? Failure)?.description ?? (error as NSError).localizedDescription
                out += "\(id)\tERROR\t\(message.components(separatedBy: .newlines).joined(separator: " "))\n"
            }
        }
        try? out.write(toFile: resultPath, atomically: true, encoding: .utf8)
        exit(0)
    }
    if ui {
        DispatchQueue.global(qos: .userInitiated).async(execute: work)
        NSApplication.shared.run()
    } else {
        work()
    }
}

/// Contact sheet for checking the framing by eye: the yellow box is the vertical crop, the dot the subject found.
func trackSheet(_ outPath: String, _ paths: [String], aspect: Double) {
    let cols = 12, tw = 160, th = 90, nameW = 120, rowH = th + 20
    let width = nameW + cols * (tw + 4), height = paths.count * rowH
    let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
    ctx.setFillColor(NSColor.white.cgColor)
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    let font = [NSAttributedString.Key.font: NSFont.systemFont(ofSize: 10)]
    for (row, path) in paths.enumerated() {
        let y = height - (row + 1) * rowH + 16
        (path as NSString).lastPathComponent.draw(at: NSPoint(x: 4, y: y + th / 2), withAttributes: font)
        guard let track = try? cachedTrack(path, aspect: aspect, progress: { _ in }) else { continue }
        let keys = cameraPath(track, aspect: aspect)
        let crop = cropWidth(track, aspect: aspect)
        let gen = AVAssetImageGenerator(asset: AVURLAsset(url: URL(fileURLWithPath: path)))
        gen.appliesPreferredTrackTransform = true
        gen.maximumSize = CGSize(width: tw * 2, height: th * 2)
        for c in 0..<cols {
            let t = (Double(c) + 0.5) * track.duration / Double(cols)
            let x = nameW + c * (tw + 4)
            if let img = try? gen.copyCGImage(at: CMTime(seconds: t, preferredTimescale: 600), actualTime: nil) {
                ctx.draw(img, in: CGRect(x: x, y: y, width: tw, height: th))
            }
            // Camera centre at t, from the keyframes.
            var centre = keys.first!.1
            if let after = keys.firstIndex(where: { $0.0 >= t }), after > 0 {
                let (t0, x0) = keys[after - 1], (t1, x1) = keys[after]
                centre = x0 + (x1 - x0) * (t - t0) / max(0.001, t1 - t0)
            } else if let last = keys.last, t > last.0 { centre = last.1 }
            ctx.setStrokeColor(NSColor.systemYellow.cgColor)
            ctx.setLineWidth(2)
            ctx.stroke(CGRect(x: Double(x) + (centre - crop / 2) * Double(tw), y: Double(y), width: crop * Double(tw), height: Double(th)))
            if let sample = track.samples.min(by: { abs($0.t - t) < abs($1.t - t) }), let sx = sample.x {
                ctx.setFillColor(NSColor.systemRed.cgColor)
                ctx.fillEllipse(in: CGRect(x: Double(x) + sx * Double(tw) - 3, y: Double(y + th / 2) - 3, width: 6, height: 6))
            }
            String(format: "%.1fs", t).draw(at: NSPoint(x: x, y: y - 14), withAttributes: font)
        }
    }
    let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.jpeg" as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
    CGImageDestinationFinalize(dest)
}
