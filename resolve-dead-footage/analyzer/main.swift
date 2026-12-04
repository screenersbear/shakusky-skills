// DeadFootage: the helper behind the Resolve scripts. Finds unusable stretches in video
// files for "Cut Bad Footage from Timeline", follows the subject for "Make Vertical Timeline"
// (Tracking.swift), picks moments for "Make Highlight Reel" (Highlights.swift) and finds dead
// air and ums for "Cut Dead Air from Timeline" (Audio.swift). Runs offline with Apple's own
// decoders (AVFoundation) and Vision, so nothing extra needs installing.
//
//   deadfootage analyze <job.tsv> <result.tsv> [--ui] [--long] (used by Cut Bad Footage)
//   deadfootage track <job.tsv> <result.tsv> <aspect> [--ui]   (used by Make Vertical Timeline)
//   deadfootage highlight <job.tsv> <result.tsv> <seconds|trim> <shot seconds|auto> [--ui] (Make Highlight Reel)
//   deadfootage deadair <job.tsv> <result.tsv> ums|silences [--ui] (used by Cut Dead Air)
//   deadfootage choose <title> <message> <button>...             (asks a question, prints the answer)
//   deadfootage form <title> <message> "Label=a|*b|c"... [button:Label] (drop-down menus, prints each choice)
//   deadfootage scan <video>...                                 (prints the measurements, for tuning)
//   deadfootage sheet <out.jpg> <video>...                      (contact sheet of what would be cut)
//   deadfootage tracksheet <out.jpg> <aspect> <video>...        (contact sheet of the vertical framing)
//   deadfootage alert <title> <message>                         (shows a dialog)

import AppKit
import AVFoundation
import Foundation

let supportDir = (NSHomeDirectory() as NSString).appendingPathComponent("Library/Application Support/Dead Footage Tools")
let cacheDir = (NSHomeDirectory() as NSString).appendingPathComponent("Library/Caches/Dead Footage Tools")
let cacheVersion = "v5"

// Frame sizes the measurements are taken at (16:9; other shapes get squeezed, which is fine for these checks).
let W = 640, H = 360          // brightness and sharpness
let MW = 160, MH = 90         // how much changed since the last sample
let SW = 64, SH = 36          // camera movement

// MARK: - Settings

struct Settings {
    var samplesPerSecond = 8.0
    var blackLevel: Float = 28, blackFraction: Float = 0.97, blackMinSeconds = 0.5
    var whiteLevel: Float = 250, whiteFraction: Float = 0.80, whiteMinSeconds = 1.0
    var blurRelative: Float = 0, blurAbsolute: Float = 150, blurMinSeconds = 1.0
    var shakeSpeed: Float = 0.9, shakeJerk: Float = 0.9, shakeMinSeconds = 0.75
    var staticChange: Float = 1.2, staticDullSeconds = 5.0, staticAnySeconds = 120.0
    var dullContrast: Float = 10
    var edgeMinSeconds = 0.125, shortClipSeconds = 1.5
    var minGoodSeconds = 1.0, mergeGapSeconds = 0.5
    // Highlight reels (Highlights.swift)
    var sceneGapMinutes = 15.0, sceneShortGapMinutes = 3.0
    var sceneLookChange: Float = 0.25, duplicateSimilarity: Float = 0.9
    var sizeCloseFace = 0.25, sizeWideFace = 0.13, sizeVarietyLeeway = 0.15
    // "No limit (trim)" highlight
    var trimMomentChange: Float = 0.15, trimRepeatSimilarity: Float = 0.9, trimMaxSeconds = 6.0, trimTalking = 0.4
    // Dead air and ums (Audio.swift)
    var silenceMinSeconds = 0.6, silencePadSeconds = 0.15, speechMinVoiced = 0.08
    var umMinSeconds = 0.3, umPitchSpread = 0.8, umSteadiness = 1.0

    static func load() -> Settings {
        var s = Settings()
        let path = (supportDir as NSString).appendingPathComponent("settings.txt")
        guard let text = try? String(contentsOfFile: path, encoding: .utf8) else { return s }
        for raw in text.split(separator: "\n") {
            let line = raw.split(separator: "#", maxSplits: 1, omittingEmptySubsequences: false)[0]
            let kv = line.split(separator: "=", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
            guard kv.count == 2, let v = Double(kv[1]) else { continue }
            let f = Float(v)
            switch kv[0] {
            case "samples_per_second": s.samplesPerSecond = max(2, min(24, v))
            case "black_level": s.blackLevel = f
            case "black_fraction": s.blackFraction = f
            case "black_min_seconds": s.blackMinSeconds = v
            case "white_level": s.whiteLevel = f
            case "white_fraction": s.whiteFraction = f
            case "white_min_seconds": s.whiteMinSeconds = v
            case "blur_relative": s.blurRelative = f
            case "blur_absolute": s.blurAbsolute = f
            case "blur_min_seconds": s.blurMinSeconds = v
            case "shake_speed": s.shakeSpeed = f
            case "shake_jerk": s.shakeJerk = f
            case "shake_min_seconds": s.shakeMinSeconds = v
            case "static_change": s.staticChange = f
            case "static_dull_seconds": s.staticDullSeconds = v
            case "static_any_seconds": s.staticAnySeconds = v
            case "dull_contrast": s.dullContrast = f
            case "edge_min_seconds": s.edgeMinSeconds = v
            case "short_clip_seconds": s.shortClipSeconds = v
            case "min_good_seconds": s.minGoodSeconds = v
            case "merge_gap_seconds": s.mergeGapSeconds = v
            case "scene_gap_minutes": s.sceneGapMinutes = v
            case "scene_short_gap_minutes": s.sceneShortGapMinutes = v
            case "scene_look_change": s.sceneLookChange = f
            case "duplicate_similarity": s.duplicateSimilarity = f
            case "size_close_face": s.sizeCloseFace = v
            case "size_wide_face": s.sizeWideFace = v
            case "size_variety_leeway": s.sizeVarietyLeeway = v
            case "trim_moment_change": s.trimMomentChange = f
            case "trim_repeat_similarity": s.trimRepeatSimilarity = f
            case "trim_max_seconds": s.trimMaxSeconds = v
            case "trim_talking": s.trimTalking = v
            case "silence_min_seconds": s.silenceMinSeconds = v
            case "silence_pad_seconds": s.silencePadSeconds = v
            case "speech_min_voiced": s.speechMinVoiced = v
            case "um_min_seconds": s.umMinSeconds = v
            case "um_pitch_spread": s.umPitchSpread = v
            case "um_steadiness": s.umSteadiness = v
            default: break
            }
        }
        return s
    }
}

// MARK: - Measuring

struct Sample {
    var t: Double
    var mean: Float, std: Float      // brightness 0-255 and its spread
    var dark: Float, bright: Float   // share of the frame that is near black / near white
    var sharp: Float                 // fine detail in the sharpest parts of the frame (blur makes this drop)
    var dx: Float, dy: Float         // camera movement since the last sample, in SW x SH pixels
    var change: Float                // average pixel change since the last sample (-1 = no previous sample)
}

struct Features {
    var duration: Double
    var fps: Double
    var samples: [Sample]
    var unreadable: [(Double, Double)] = []   // stretches the decoder couldn't read (damaged frames)
}

struct Failure: Error, CustomStringConvertible {
    let description: String
    init(_ d: String) { description = d }
}

func wait<T>(_ work: @escaping () async throws -> T) throws -> T {
    let sem = DispatchSemaphore(value: 0)
    var result: Result<T, Error>!
    Task {
        do { result = .success(try await work()) } catch { result = .failure(error) }
        sem.signal()
    }
    sem.wait()
    return try result.get()
}

func luma(_ pb: CVPixelBuffer) -> [Float] {
    CVPixelBufferLockBaseAddress(pb, .readOnly)
    defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
    let w = CVPixelBufferGetWidth(pb), h = CVPixelBufferGetHeight(pb)
    let bpr = CVPixelBufferGetBytesPerRow(pb)
    let base = CVPixelBufferGetBaseAddress(pb)!.assumingMemoryBound(to: UInt8.self)
    var out = [Float](repeating: 0, count: W * H)
    // Box-average down to W x H (a no-op copy when the decoder already scaled it).
    for oy in 0..<H {
        let y0 = oy * h / H, y1 = max(y0 + 1, (oy + 1) * h / H)
        let ys = max(1, (y1 - y0) / 4)
        for ox in 0..<W {
            let x0 = ox * w / W, x1 = max(x0 + 1, (ox + 1) * w / W)
            let xs = max(1, (x1 - x0) / 4)
            var sum: Float = 0, n: Float = 0
            var y = y0
            while y < y1 {
                let row = base + y * bpr
                var x = x0
                while x < x1 {
                    let p = row + x * 4
                    sum += 0.0722 * Float(p[0]) + 0.7152 * Float(p[1]) + 0.2126 * Float(p[2])
                    n += 1
                    x += xs
                }
                y += ys
            }
            out[oy * W + ox] = sum / n
        }
    }
    return out
}

func shrink(_ img: [Float], _ w: Int, _ h: Int, to ow: Int, _ oh: Int) -> [Float] {
    var out = [Float](repeating: 0, count: ow * oh)
    for oy in 0..<oh {
        let y0 = oy * h / oh, y1 = (oy + 1) * h / oh
        for ox in 0..<ow {
            let x0 = ox * w / ow, x1 = (ox + 1) * w / ow
            var sum: Float = 0
            for y in y0..<y1 { for x in x0..<x1 { sum += img[y * w + x] } }
            out[oy * ow + ox] = sum / Float((y1 - y0) * (x1 - x0))
        }
    }
    return out
}

/// Fine detail of the three sharpest tiles in a 16 x 8 grid. Using the sharpest parts rather than
/// the whole frame keeps shallow-focus shots (sharp face, soft background) from reading as blurry.
func sharpness(_ img: [Float], _ w: Int, _ h: Int) -> Float {
    var tiles: [Float] = []
    for ty in 0..<8 {
        for tx in 0..<16 {
            let x0 = max(1, tx * w / 16), x1 = min(w - 1, (tx + 1) * w / 16)
            let y0 = max(1, ty * h / 8), y1 = min(h - 1, (ty + 1) * h / 8)
            var sum: Float = 0, sum2: Float = 0, n: Float = 0
            for y in y0..<y1 {
                for x in x0..<x1 {
                    let i = y * w + x
                    let l = 4 * img[i] - img[i - 1] - img[i + 1] - img[i - w] - img[i + w]
                    sum += l; sum2 += l * l; n += 1
                }
            }
            tiles.append(sum2 / n - (sum / n) * (sum / n))
        }
    }
    tiles.sort(by: >)
    return (tiles[0] + tiles[1] + tiles[2]) / 3
}

// Finds the shift that best lines up the previous frame with this one.
func cameraShift(_ prev: [Float], _ cur: [Float]) -> (dx: Float, dy: Float) {
    let rx = 14, ry = 9
    var best = Float.greatestFiniteMagnitude, bx = 0, by = 0, still: Float = 0
    for sy in -ry...ry {
        for sx in -rx...rx {
            var sad: Float = 0
            for y in ry..<(SH - ry) {
                let c = y * SW, p = (y + sy) * SW + sx
                for x in rx..<(SW - rx) { sad += abs(cur[c + x] - prev[p + x]) }
            }
            if sx == 0 && sy == 0 { still = sad }
            // Slight preference for no movement so flat, featureless frames don't read as moving.
            let cost = sad * (1 + 0.002 * Float(abs(sx) + abs(sy)))
            if cost < best { best = cost; bx = sx; by = sy }
        }
    }
    // A shift that barely beats standing still is just noise being matched (flat walls,
    // floors, lens cap), so count it as no movement.
    if best > 0.85 * still { return (0, 0) }
    return (Float(bx), Float(by))
}

func measure(_ path: String, _ settings: Settings, progress: (Double) -> Void) throws -> Features {
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    guard let track = try wait({ try await asset.loadTracks(withMediaType: .video) }).first else {
        throw Failure("no video in this file")
    }
    let duration = try wait { try await asset.load(.duration) }.seconds
    let fps = Double(try wait { try await track.load(.nominalFrameRate) })

    let step = 1 / settings.samplesPerSecond
    var next = 0.0
    var samples: [Sample] = []
    var unreadable: [(Double, Double)] = []
    var prevMid: [Float]? = nil, prevSmall: [Float]? = nil
    var resumeAt = 0.0
    // A damaged frame stops the decoder, so on failure skip ahead and carry on reading.
    while resumeAt < duration {
        let reader = try AVAssetReader(asset: asset)
        reader.timeRange = CMTimeRange(start: CMTime(seconds: resumeAt, preferredTimescale: 600),
                                       end: CMTime(seconds: duration, preferredTimescale: 600))
        let output = AVAssetReaderTrackOutput(track: track, outputSettings: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
            kCVPixelBufferWidthKey as String: W,
            kCVPixelBufferHeightKey as String: H,
        ])
        output.alwaysCopiesSampleData = false
        reader.add(output)
        guard reader.startReading() else { throw Failure(reader.error?.localizedDescription ?? "can't read this file") }
        var lastRead = resumeAt
        while let sb = output.copyNextSampleBuffer() {
            let t = CMSampleBufferGetPresentationTimeStamp(sb).seconds
            lastRead = t
            guard t + 0.001 >= next, let pb = CMSampleBufferGetImageBuffer(sb) else { continue }
            next = t + step
            let y = luma(pb)
            var sum: Float = 0, sum2: Float = 0, dark: Float = 0, bright: Float = 0
            for v in y {
                sum += v; sum2 += v * v
                if v < settings.blackLevel { dark += 1 }
                if v >= settings.whiteLevel { bright += 1 }
            }
            let n = Float(y.count), mean = sum / n
            let mid = shrink(y, W, H, to: MW, MH), small = shrink(y, W, H, to: SW, SH)
            var s = Sample(t: t, mean: mean, std: (max(0, sum2 / n - mean * mean)).squareRoot(),
                           dark: dark / n, bright: bright / n, sharp: sharpness(y, W, H),
                           dx: 0, dy: 0, change: -1)
            if let pm = prevMid, let ps = prevSmall {
                var c: Float = 0
                for i in 0..<mid.count { c += abs(mid[i] - pm[i]) }
                s.change = c / Float(mid.count)
                (s.dx, s.dy) = cameraShift(ps, small)
            }
            prevMid = mid; prevSmall = small
            samples.append(s)
            if duration > 0 { progress(min(1, t / duration)) }
        }
        guard reader.status == .failed else { break }
        let gapStart = max(resumeAt, lastRead + 1 / max(fps, 1))
        resumeAt = gapStart + 0.5
        unreadable.append((gapStart, min(duration, resumeAt)))
        prevMid = nil; prevSmall = nil
        next = resumeAt
    }
    if samples.isEmpty { throw Failure("no frames could be read") }
    // Neighbouring failures make one damaged stretch.
    var gaps: [(Double, Double)] = []
    for g in unreadable {
        if let last = gaps.last, g.0 <= last.1 + 0.6 { gaps[gaps.count - 1].1 = g.1 } else { gaps.append(g) }
    }
    return Features(duration: duration, fps: fps, samples: samples, unreadable: gaps)
}

// MARK: - Cache (so re-running after a settings change is instant)

func cacheFile(for path: String, _ settings: Settings) -> String? {
    guard let attrs = try? FileManager.default.attributesOfItem(atPath: path),
          let size = attrs[.size] as? NSNumber, let date = attrs[.modificationDate] as? Date else { return nil }
    let key = "\(cacheVersion)|\(path)|\(size)|\(date.timeIntervalSince1970)|\(settings.samplesPerSecond)|\(settings.blackLevel)|\(settings.whiteLevel)"
    var hash: UInt64 = 0xcbf29ce484222325
    for b in key.utf8 { hash = (hash ^ UInt64(b)) &* 0x100000001b3 }
    return (cacheDir as NSString).appendingPathComponent(String(format: "%016llx.tsv", hash))
}

func loadCached(_ file: String) -> Features? {
    guard let text = try? String(contentsOfFile: file, encoding: .utf8) else { return nil }
    let lines = text.split(separator: "\n")
    guard let head = lines.first?.split(separator: "\t", omittingEmptySubsequences: false), head.count == 3,
          let duration = Double(head[0]), let fps = Double(head[1]) else { return nil }
    let gaps = head[2].split(separator: ",").compactMap { g -> (Double, Double)? in
        let ab = g.split(separator: "-").compactMap { Double($0) }
        return ab.count == 2 ? (ab[0], ab[1]) : nil
    }
    var samples: [Sample] = []
    for line in lines.dropFirst() {
        let v = line.split(separator: "\t").compactMap { Double($0) }
        guard v.count == 9 else { return nil }
        samples.append(Sample(t: v[0], mean: Float(v[1]), std: Float(v[2]), dark: Float(v[3]), bright: Float(v[4]),
                              sharp: Float(v[5]), dx: Float(v[6]), dy: Float(v[7]), change: Float(v[8])))
    }
    return Features(duration: duration, fps: fps, samples: samples, unreadable: gaps)
}

func saveCached(_ f: Features, _ file: String) {
    try? FileManager.default.createDirectory(atPath: cacheDir, withIntermediateDirectories: true)
    var out = "\(f.duration)\t\(f.fps)\t\(f.unreadable.map { "\($0.0)-\($0.1)" }.joined(separator: ","))\n"
    for s in f.samples {
        out += String(format: "%.4f\t%.2f\t%.2f\t%.4f\t%.4f\t%.2f\t%.0f\t%.0f\t%.3f\n",
                      s.t, s.mean, s.std, s.dark, s.bright, s.sharp, s.dx, s.dy, s.change)
    }
    try? out.write(toFile: file, atomically: true, encoding: .utf8)
}

func features(_ path: String, _ settings: Settings, progress: (Double) -> Void) throws -> Features {
    let file = cacheFile(for: path, settings)
    if let file, let f = loadCached(file) { return f }
    let f = try measure(path, settings, progress: progress)
    if let file { saveCached(f, file) }
    return f
}

// MARK: - Deciding what's bad

struct Segment {
    var start: Double, end: Double
    var reasons: [String]
}

func seconds(_ s: Double) -> String {
    s >= 60 ? String(format: "%dm%02ds", Int(s) / 60, Int(s) % 60) : String(format: "%.0fs", s)
}

/// Runs of consecutive true values, as sample index ranges.
func runs(_ flags: [Bool]) -> [ClosedRange<Int>] {
    var out: [ClosedRange<Int>] = [], start: Int? = nil
    for (i, f) in flags.enumerated() {
        if f, start == nil { start = i }
        if !f, let s = start { out.append(s...(i - 1)); start = nil }
    }
    if let s = start { out.append(s...(flags.count - 1)) }
    return out
}

/// Fills short false gaps between true values (so a stretch reads as one run).
func bridge(_ flags: [Bool], _ maxGap: Int) -> [Bool] {
    var out = flags
    var lastTrue: Int? = nil
    for i in flags.indices where flags[i] {
        if let l = lastTrue, i - l - 1 <= maxGap { for j in (l + 1)..<i { out[j] = true } }
        lastTrue = i
    }
    return out
}

func percentile(_ values: [Float], _ p: Float) -> Float {
    guard !values.isEmpty else { return 0 }
    let sorted = values.sorted()
    return sorted[min(sorted.count - 1, Int(Float(sorted.count - 1) * p))]
}

/// `keepStill` gets the chance to keep a still stretch that would otherwise be cut, told whether
/// the frame is featureless (floor, wall, inside a bag); it returns a reason to keep it, or nil.
func findBad(_ f: Features, _ st: Settings, keepStill: ((Double, Double, Bool) -> String?)? = nil) -> [Segment] {
    let s = f.samples, n = s.count
    let dt = 1 / st.samplesPerSecond
    let dtf = Float(dt)
    func span(_ r: ClosedRange<Int>) -> (Double, Double) {
        (s[r.lowerBound].t, min(f.duration, s[r.upperBound].t + dt))
    }
    let samplesFor = { (secs: Double) in max(1, Int((secs * st.samplesPerSecond).rounded())) }

    let black = s.map { $0.dark >= st.blackFraction }
    let white = s.map { $0.bright >= st.whiteFraction }
    let speed = s.map { hypotf($0.dx / Float(SW), $0.dy / Float(SH)) / dtf }
    var jerk = [Float](repeating: 0, count: n)
    for i in 1..<max(1, n) {
        jerk[i] = hypotf((s[i].dx - s[i - 1].dx) / Float(SW), (s[i].dy - s[i - 1].dy) / Float(SH)) / dtf
    }
    let shakyRaw = (0..<n).map { !black[$0] && !white[$0] && speed[$0] >= st.shakeSpeed && jerk[$0] >= st.shakeJerk }
    let shaky = bridge(shakyRaw, samplesFor(0.5))

    let usable = (0..<n).filter { !black[$0] && !white[$0] && !shaky[$0] }
    let reference = percentile(usable.map { s[$0].sharp }, 0.9)
    let blurLine = max(st.blurAbsolute, st.blurRelative * reference)
    let soft = (0..<n).map { !black[$0] && !white[$0] && !shaky[$0] && s[$0].sharp < blurLine }
    let moving = (0..<n).map { soft[$0] && speed[$0] >= 0.6 }
    let blurry = bridge(soft, samplesFor(0.25))
    let still = (0..<n).map { s[$0].change >= 0 && s[$0].change < st.staticChange && speed[$0] < 0.05 }

    var found = f.unreadable.map { Segment(start: $0.0, end: $0.1, reasons: ["damaged frames (can't be read)"]) }
    if f.duration < st.shortClipSeconds {
        return [Segment(start: 0, end: f.duration, reasons: ["too short (accidental recording)"])]
    }
    func add(_ flags: [Bool], _ minSeconds: Double, _ reason: (ClosedRange<Int>, Double) -> String?) {
        for r in runs(flags) {
            let (a, b) = span(r)
            // Fumbles right at the start or end of a clip are short, so those get a lower bar.
            let atEdge = a <= st.minGoodSeconds || b >= f.duration - st.minGoodSeconds
            let needed = atEdge ? min(minSeconds, st.edgeMinSeconds) : minSeconds
            if b - a + 0.001 >= needed, let why = reason(r, b - a) { found.append(Segment(start: a, end: b, reasons: [why])) }
        }
    }
    add(black, st.blackMinSeconds) { _, _ in "black / lens cap" }
    add(white, st.whiteMinSeconds) { _, _ in "blown out" }
    add(shaky, st.shakeMinSeconds) { _, _ in "shaky / camera moving" }
    add(blurry, st.blurMinSeconds) { r, _ in
        r.filter { moving[$0] }.count * 2 >= r.filter { soft[$0] }.count ? "camera moving (motion blur)" : "blurry / out of focus"
    }
    add(still, min(st.staticDullSeconds, st.staticAnySeconds)) { r, len in
        // Dull = nothing to look at (featureless, blurry or black). Dark alone doesn't count: night shots are dark.
        let dull = r.filter { s[$0].std < st.dullContrast || blurry[$0] || black[$0] }.count
        var why: String? = nil
        let featureless = Double(dull) >= 0.6 * Double(r.count)
        if featureless, len >= st.staticDullSeconds { why = "camera left rolling" }
        else if len >= st.staticAnySeconds { why = "no movement for \(seconds(len))" }
        if why != nil, let keepStill {
            let (a, b) = span(r)
            if keepStill(a, b, featureless && len >= st.staticDullSeconds) != nil { return nil }
        }
        return why
    }

    // Merge overlapping or nearly touching bad stretches.
    found.sort { $0.start < $1.start }
    var merged: [Segment] = []
    for seg in found {
        if var last = merged.last, seg.start <= last.end + st.mergeGapSeconds {
            last.end = max(last.end, seg.end)
            for r in seg.reasons where !last.reasons.contains(r) { last.reasons.append(r) }
            merged[merged.count - 1] = last
        } else {
            merged.append(seg)
        }
    }
    // Good slivers too short to use get cut along with the bad stretch next to them.
    var result: [Segment] = []
    for (i, var seg) in merged.enumerated() {
        let prevEnd = result.last?.end ?? 0
        if seg.start - prevEnd < st.minGoodSeconds {
            if var last = result.last {
                last.end = seg.end
                for r in seg.reasons where !last.reasons.contains(r) { last.reasons.append(r) }
                result[result.count - 1] = last
                continue
            }
            seg.start = 0
        }
        if i == merged.count - 1, f.duration - seg.end < st.minGoodSeconds { seg.end = f.duration }
        result.append(seg)
    }
    if let last = result.last, last.end < f.duration, f.duration - last.end < st.minGoodSeconds {
        result[result.count - 1].end = f.duration
    }
    return result
}

// MARK: - Progress window

final class ProgressWindow: NSObject {
    let panel: NSPanel
    let title = NSTextField(labelWithString: "Checking footage…")
    let detail = NSTextField(labelWithString: "")
    let bar = NSProgressIndicator()
    var cancelled = false

    override init() {
        panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 420, height: 112),
                        styleMask: [.titled], backing: .buffered, defer: false)
        super.init()
        panel.title = "Cut Bad Footage"
        panel.level = .floating
        panel.hidesOnDeactivate = false   // stay visible while Resolve is the app in front
        title.font = .boldSystemFont(ofSize: 13)
        detail.font = .systemFont(ofSize: 11)
        detail.textColor = .secondaryLabelColor
        detail.lineBreakMode = .byTruncatingMiddle
        bar.isIndeterminate = false
        bar.minValue = 0; bar.maxValue = 1
        let cancel = NSButton(title: "Cancel", target: self, action: #selector(stop))
        let view = panel.contentView!
        for (v, frame) in [(title, NSRect(x: 20, y: 80, width: 380, height: 18)),
                           (detail, NSRect(x: 20, y: 60, width: 380, height: 16)),
                           (bar, NSRect(x: 20, y: 36, width: 380, height: 16)),
                           (cancel, NSRect(x: 316, y: 6, width: 90, height: 28))] as [(NSView, NSRect)] {
            v.frame = frame
            view.addSubview(v)
        }
        panel.center()
        panel.orderFrontRegardless()
    }

    @objc func stop() { cancelled = true; detail.stringValue = "Stopping…" }
}

// MARK: - Commands

/// Why a still stretch is worth keeping: someone in shot most of the time (interview, tripod
/// portrait) or, unless the frame is featureless, someone talking. Nil when neither, i.e. probably
/// a camera left rolling. Chatter nearby doesn't save a camera pointed at the floor.
func reasonToKeepStill(_ path: String, _ a: Double, _ b: Double, featureless: Bool = false) -> String? {
    if let track = try? cachedTrack(path, aspect: 0.5625, progress: { _ in }) {
        let inside = track.samples.filter { $0.t >= a && $0.t < b }
        let people = inside.filter { ["face", "person", "group"].contains($0.kind) }.count
        if !inside.isEmpty && Double(people) >= 0.5 * Double(inside.count) { return "someone in shot" }
    }
    if featureless { return nil }
    if let audio = (try? cachedAudio(path, progress: { _ in })) ?? nil, let voiced = voicedFraction(audio, voiceFloor(audio), a, b),
       voiced >= 0.15 { return "someone talking" }
    return nil
}

/// A file's quiet level: voices count when well above it.
func voiceFloor(_ audio: AudioFeatures) -> Float { audio.db.isEmpty ? 0 : audio.db.sorted()[audio.db.count / 10] }

/// The share of a stretch (seconds into the file) with a voice in it: pitched sound 6 dB above the floor.
func voicedFraction(_ audio: AudioFeatures, _ floor: Float, _ a: Double, _ b: Double) -> Double? {
    let i0 = max(0, Int(a / audioHop)), i1 = min(audio.db.count, Int(b / audioHop))
    guard i1 > i0 else { return nil }
    return Double((i0..<i1).filter { audio.pitch[$0] > 0 && audio.db[$0] > floor + 6 }.count) / Double(i1 - i0)
}

/// `expectLong`: the timeline has long still shots on purpose, so nothing with something to look
/// at is cut for holding still.
func analyze(jobPath: String, resultPath: String, ui: Bool, expectLong: Bool = false) {
    let settings = Settings.load()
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

    let work = {
        var out = ""
        for (index, (id, path)) in items.enumerated() {
            if window?.cancelled == true { exit(2) }
            let name = (path as NSString).lastPathComponent
            print("Checking \(index + 1) of \(items.count): \(name)")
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
                let f = try features(path, settings) { part in
                    if window?.cancelled == true { exit(2) }
                    update(part)
                }
                out += "\(id)\tOK\t\(f.duration)\t\(f.fps)\n"
                // Long still stretches are only cut when nobody is in them or talking (or never, if expected).
                var kept: [(Double, Double, String)] = []
                // "Expect long clips" keeps every still shot that has something to look at; a featureless
                // one (floor, wall) still needs someone in it.
                let bad = findBad(f, settings) { a, b, featureless in
                    let why = expectLong && !featureless ? "long clips expected"
                        : reasonToKeepStill(path, a, b, featureless: featureless)
                    if let why { kept.append((a, b, why)) }
                    return why
                }
                for seg in bad {
                    out += "\(id)\tBAD\t\(seg.start)\t\(seg.end)\t\(seg.reasons.joined(separator: " + "))\n"
                }
                for k in kept { out += "\(id)\tKEPT\t\(k.0)\t\(k.1)\t\(k.2)\n" }
            } catch {
                let message = (error as? Failure)?.description ?? (error as NSError).localizedDescription
                out += "\(id)\tERROR\t\(message.components(separatedBy: .newlines).joined(separator: " ").replacingOccurrences(of: "\t", with: " "))\n"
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

func scan(_ paths: [String]) {
    let settings = Settings.load()
    for path in paths {
        print("== \((path as NSString).lastPathComponent)")
        do {
            let f = try features(path, settings) { _ in }
            print(String(format: "duration %.2fs  fps %.3f  samples %d", f.duration, f.fps, f.samples.count))
            print("    t   mean   std  dark bright  sharp  dx  dy change")
            for s in f.samples {
                print(String(format: "%5.2f %6.1f %5.1f %5.2f %5.2f %6.1f %3.0f %3.0f %6.2f",
                             s.t, s.mean, s.std, s.dark, s.bright, s.sharp, s.dx, s.dy, s.change))
            }
            let bad = findBad(f, settings)
            if bad.isEmpty { print("-> all good") }
            for seg in bad {
                print(String(format: "-> BAD %.2f-%.2f  %@", seg.start, seg.end, seg.reasons.joined(separator: " + ")))
            }
        } catch {
            print("-> ERROR \(error)")
        }
    }
}

/// Contact sheet for checking the results by eye: one row per clip, red frames = would be cut.
func sheet(_ outPath: String, _ paths: [String]) {
    let settings = Settings.load()
    let cols = 16, tw = 120, th = 68, nameW = 120, rowH = th + 22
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
        guard let f = try? features(path, settings, progress: { _ in }) else { continue }
        let bad = findBad(f, settings)
        let gen = AVAssetImageGenerator(asset: AVURLAsset(url: URL(fileURLWithPath: path)))
        gen.maximumSize = CGSize(width: tw * 2, height: th * 2)
        gen.requestedTimeToleranceBefore = CMTime(value: 1, timescale: 24)
        gen.requestedTimeToleranceAfter = CMTime(value: 1, timescale: 24)
        for c in 0..<cols {
            let t = (Double(c) + 0.5) * f.duration / Double(cols)
            let x = nameW + c * (tw + 4)
            let seg = bad.first { t >= $0.start && t < $0.end }
            if seg != nil {
                ctx.setFillColor(NSColor.red.cgColor)
                ctx.fill(CGRect(x: x - 2, y: y - 2, width: tw + 4, height: th + 4))
            }
            if let img = try? gen.copyCGImage(at: CMTime(seconds: t, preferredTimescale: 600), actualTime: nil) {
                ctx.draw(img, in: CGRect(x: x, y: y, width: tw, height: th))
            }
            let tag = seg.map { " " + $0.reasons.map { String($0.prefix(5)) }.joined(separator: "+") } ?? ""
            String(format: "%.1fs%@", t, tag).draw(at: NSPoint(x: x, y: y - 14), withAttributes: font)
        }
    }
    let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.jpeg" as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
    CGImageDestinationFinalize(dest)
}

func alert(_ title: String, _ message: String) {
    NSApplication.shared.setActivationPolicy(.accessory)
    NSApplication.shared.activate(ignoringOtherApps: true)
    let a = NSAlert()
    a.messageText = title
    a.informativeText = message
    a.runModal()
}

let args = CommandLine.arguments
switch args.count > 1 ? args[1] : "" {
case "analyze" where args.count >= 4:
    analyze(jobPath: args[2], resultPath: args[3], ui: args.contains("--ui"), expectLong: args.contains("--long"))
case "scan" where args.count >= 3:
    scan(Array(args.dropFirst(2)))
case "sheet" where args.count >= 4:
    sheet(args[2], Array(args.dropFirst(3)))
case "track" where args.count >= 5:
    trackJob(jobPath: args[2], resultPath: args[3], aspect: Double(args[4]) ?? 0.5625, ui: args.contains("--ui"))
case "highlight" where args.count >= 6:
    // seconds "trim": no length, just the usable footage without repeats
    highlightJob(jobPath: args[2], resultPath: args[3], seconds: args[4] == "trim" ? nil : (Double(args[4]) ?? 15),
                 shotSeconds: Double(args[5]), ui: args.contains("--ui"))
case "highlightsheet" where args.count >= 6:
    highlightSheet(args[2], seconds: args[3] == "trim" ? nil : (Double(args[3]) ?? 15), shotSeconds: Double(args[4]),
                   Array(args.dropFirst(5)))
case "form" where args.count >= 5:
    form(args[2], args[3], Array(args.dropFirst(4)))
case "formsheet" where args.count >= 6:
    formSheet(args[2], args[3], args[4], Array(args.dropFirst(5)))
case "choose" where args.count >= 5:
    choose(args[2], args[3], Array(args.dropFirst(4)))
case "deadair" where args.count >= 5:
    deadAirJob(jobPath: args[2], resultPath: args[3], ums: args[4] == "ums", ui: args.contains("--ui"))
case "audioscan" where args.count >= 3:
    audioScan(Array(args.dropFirst(2)))
case "audioframes" where args.count >= 5:
    audioFrames(args[2], from: Double(args[3]) ?? 0, to: Double(args[4]) ?? 1)
case "audiosheet" where args.count >= 6:
    audioSheet(args[2], args[3], from: Double(args[4]) ?? 0, to: Double(args[5]) ?? 10)
case "scenes" where args.count >= 3:
    sceneReport(Array(args.dropFirst(2)))
case "verticalxml" where args.count >= 6:
    verticalXML(args[2], args[3], width: Int(args[4]) ?? 1080, height: Int(args[5]) ?? 1920)
case "sizesheet" where args.count >= 5:
    sizeSheet(args[2], every: Double(args[3]) ?? 4, Array(args.dropFirst(4)))
case "tracksheet" where args.count >= 5:
    trackSheet(args[2], Array(args.dropFirst(4)), aspect: Double(args[3]) ?? 0.5625)
case "alert" where args.count >= 4:
    alert(args[2], args[3])
default:
    print("usage: deadfootage analyze <job.tsv> <result.tsv> [--ui] | track <job.tsv> <result.tsv> <aspect> [--ui] | scan <video>... | sheet <out.jpg> <video>... | tracksheet <out.jpg> <aspect> <video>... | alert <title> <message>")
    exit(1)
}
