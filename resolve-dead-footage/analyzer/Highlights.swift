// Highlight reels for "Make Highlight Reel": groups a timeline's clips into scenes by how
// alike they look (Apple Vision image fingerprints) and when they were shot, scores short
// moments in each clip (sharp, steady, someone in shot, not dead footage), then picks a
// set that shares the time evenly between scenes, mixes shot sizes (ShotSize.swift) and
// avoids near-duplicate shots.

import Accelerate
import AppKit
import AVFoundation
import Vision

let printVersion = "p1"
let printSamplesPerSecond = 1.0

/// Image fingerprints through a file, one per second: frames that look alike have nearby vectors.
struct Prints {
    var times: [Double]
    var vectors: [[Float]]   // unit length, so a dot product is the cosine similarity
}

func similarity(_ a: [Float], _ b: [Float]) -> Float {
    var s: Float = 0
    vDSP_dotpr(a, 1, b, 1, &s, vDSP_Length(min(a.count, b.count)))
    return s
}

func meanVector(_ vs: [[Float]]) -> [Float]? {
    guard let first = vs.first else { return nil }
    var m = [Float](repeating: 0, count: first.count)
    for v in vs { for i in 0..<min(m.count, v.count) { m[i] += v[i] } }
    let len = max(1e-6, m.reduce(0) { $0 + $1 * $1 }.squareRoot())
    return m.map { $0 / len }
}

private func fingerprint(_ pb: CVPixelBuffer) -> [Float]? {
    let request = VNGenerateImageFeaturePrintRequest()
    try? VNImageRequestHandler(cvPixelBuffer: pb, options: [:]).perform([request])
    guard let print = request.results?.first as? VNFeaturePrintObservation, print.elementType == .float else { return nil }
    var v = print.data.withUnsafeBytes { Array($0.bindMemory(to: Float.self).prefix(print.elementCount)) }
    let len = max(1e-6, v.reduce(0) { $0 + $1 * $1 }.squareRoot())
    for i in v.indices { v[i] /= len }
    return v
}

func computePrints(_ path: String, progress: (Double) -> Void) throws -> Prints {
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    guard let track = try wait({ try await asset.loadTracks(withMediaType: .video) }).first else {
        throw Failure("no video in this file")
    }
    let duration = try wait { try await asset.load(.duration) }.seconds
    let natural = try wait { try await track.load(.naturalSize) }
    let scale = min(1, 480 / Double(natural.width))
    let reader = try AVAssetReader(asset: asset)
    let output = AVAssetReaderTrackOutput(track: track, outputSettings: [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
        kCVPixelBufferWidthKey as String: Int(Double(natural.width) * scale),
        kCVPixelBufferHeightKey as String: Int(Double(natural.height) * scale),
    ])
    output.alwaysCopiesSampleData = false
    reader.add(output)
    guard reader.startReading() else { throw Failure(reader.error?.localizedDescription ?? "can't read this file") }
    var prints = Prints(times: [], vectors: [])
    var next = 0.0
    while let sb = output.copyNextSampleBuffer() {
        let t = CMSampleBufferGetPresentationTimeStamp(sb).seconds
        guard t + 0.001 >= next, let pb = CMSampleBufferGetImageBuffer(sb) else { continue }
        next = t + 1 / printSamplesPerSecond
        if let v = fingerprint(pb) {
            prints.times.append(t)
            prints.vectors.append(v)
        }
        if duration > 0 { progress(min(1, t / duration)) }
    }
    if prints.vectors.isEmpty { throw Failure("no frames could be read") }
    return prints
}

private func printsCacheFile(_ path: String) -> String? {
    guard let attrs = try? FileManager.default.attributesOfItem(atPath: path),
          let size = attrs[.size] as? NSNumber, let date = attrs[.modificationDate] as? Date else { return nil }
    let key = "\(printVersion)|\(path)|\(size)|\(date.timeIntervalSince1970)"
    var hash: UInt64 = 0xcbf29ce484222325
    for b in key.utf8 { hash = (hash ^ UInt64(b)) &* 0x100000001b3 }
    return (cacheDir as NSString).appendingPathComponent(String(format: "prints-%016llx.bin", hash))
}

/// Cache layout: count, dims (Int32), then per print its time (Float64) and dims Float32s.
func cachedPrints(_ path: String, progress: (Double) -> Void) throws -> Prints {
    let file = printsCacheFile(path)
    if let file, let data = FileManager.default.contents(atPath: file), data.count >= 8 {
        let parsed: Prints? = data.withUnsafeBytes { raw in
            let count = Int(raw.loadUnaligned(fromByteOffset: 0, as: Int32.self))
            let dims = Int(raw.loadUnaligned(fromByteOffset: 4, as: Int32.self))
            guard count > 0, dims > 0, data.count == 8 + count * (8 + dims * 4) else { return nil }
            var p = Prints(times: [], vectors: [])
            var o = 8
            for _ in 0..<count {
                p.times.append(raw.loadUnaligned(fromByteOffset: o, as: Double.self))
                o += 8
                p.vectors.append((0..<dims).map { raw.loadUnaligned(fromByteOffset: o + $0 * 4, as: Float.self) })
                o += dims * 4
            }
            return p
        }
        if let parsed { return parsed }
    }
    let prints = try computePrints(path, progress: progress)
    if let file {
        var data = Data()
        var count = Int32(prints.vectors.count), dims = Int32(prints.vectors[0].count)
        data.append(Data(bytes: &count, count: 4))
        data.append(Data(bytes: &dims, count: 4))
        for (t, v) in zip(prints.times, prints.vectors) {
            var time = t
            data.append(Data(bytes: &time, count: 8))
            v.withUnsafeBytes { data.append(contentsOf: $0) }
        }
        try? FileManager.default.createDirectory(atPath: cacheDir, withIntermediateDirectories: true)
        try? data.write(to: URL(fileURLWithPath: file))
    }
    return prints
}

/// When the clip was recorded: the camera's creation date, else the file's date.
func recordingDate(_ path: String) -> Date? {
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    if let item = try? wait({ try await asset.load(.creationDate) }),
       let date = try? wait({ try await item.load(.dateValue) }) { return date }
    return (try? FileManager.default.attributesOfItem(atPath: path))?[.modificationDate] as? Date
}

// MARK: Calibration (debug)

/// Prints, for clips in order, how different each one looks from the one before and the gap in time.
func sceneReport(_ paths: [String]) {
    var previous: [Float]? = nil, previousDate: Date? = nil
    for path in paths {
        let name = (path as NSString).lastPathComponent
        guard let prints = try? cachedPrints(path, progress: { _ in }), let mean = meanVector(prints.vectors) else {
            print("\(name)  (unreadable)")
            continue
        }
        let date = recordingDate(path)
        let diff = previous.map { 1 - similarity($0, mean) }
        let gap = (date != nil && previousDate != nil) ? date!.timeIntervalSince(previousDate!) : nil
        // How varied the clip is inside: average difference between its own seconds.
        var inside: Float = 0
        for v in prints.vectors { inside += 1 - similarity(v, mean) }
        inside /= Float(prints.vectors.count)
        print(String(format: "%@  diff %@  gap %@  inside %.3f  dims %d  %@", name,
                     diff.map { String(format: "%.3f", $0) } ?? "  -  ",
                     gap.map { String(format: "%6.0fs", $0) } ?? "   -   ", inside, mean.count,
                     date.map { ISO8601DateFormatter().string(from: $0) } ?? "no date"))
        previous = mean
        previousDate = date
    }
}

// MARK: Planning

struct HighlightItem {
    var id: String
    var path: String
    var start: Double, end: Double   // the part of the file used on the timeline, in seconds
    var marks: [Double] = []         // moments someone marked to be in the reel (seconds into the file)
    var keep = false                 // the whole clip was marked: its best moment goes in
}

struct Shot {
    var item: Int
    var start: Double, end: Double
    var scene: Int
    var score: Double
    var vector: [Float]
    var face: Bool
    var size: ShotSize?              // close-up, medium, wide or no one (nil if it couldn't be measured)
    var marked = false               // put in because someone marked it
}

struct HighlightPlan {
    var scenes: [[Int]] = []      // item indexes per scene, in timeline order
    var shots: [Shot] = []        // the chosen shots, in timeline order
    var wanted: [Int] = []        // shots each scene was meant to get (an equal share)
    var got: [Int] = []           // shots each scene actually got
    var relaxed = 0               // shots that needed the looser rules (similar-looking or weaker moments)
    var markedDropped = 0         // marked moments that didn't fit in the reel
    var target = 0                // shots the reel was meant to have
    var problems: [String] = []   // clips that couldn't be read
    var trim: TrimStats? = nil    // what a trim took out (nil for a reel)
}

/// What "No limit (trim)" took out, in seconds, for the summary.
struct TrimStats {
    var timeline = 0.0            // video on the timeline
    var dead = 0.0                // dead footage
    var repeats = 0               // moments that looked like a better one that's kept
    var repeatSeconds = 0.0
    var held = 0.0                // the rest of pictures that held for longer than trim_max_seconds
    var talking = 0               // pieces kept whole because someone's talking
    var pairs: [(dropped: Shot, like: Shot)] = []   // each repeat and the kept moment it looked like (for checking)
}

private struct FileInfo {
    var features: Features
    var bad: [Segment]
    var track: Track?
    var prints: Prints
    var date: Date?
}

/// Automatic shot length: shorter cuts for shorter reels (15s: 10 shots of 1.5s, 30s: 15 of 2s).
func shotLength(for seconds: Double) -> Double {
    switch seconds {
    case ...20: return 1.5
    case ...45: return 2
    case ...120: return 2.5
    default: return 3
    }
}

/// Index of the first element whose time is at or after `t` (times ascending).
private func firstIndex<T>(_ list: [T], atOrAfter t: Double, _ time: (T) -> Double) -> Int {
    var lo = 0, hi = list.count
    while lo < hi {
        let mid = (lo + hi) / 2
        if time(list[mid]) < t { lo = mid + 1 } else { hi = mid }
    }
    return lo
}

private func within<T>(_ list: [T], _ a: Double, _ b: Double, _ time: (T) -> Double) -> ArraySlice<T> {
    let i = firstIndex(list, atOrAfter: a, time), j = firstIndex(list, atOrAfter: b, time)
    return list[i..<max(i, j)]
}

/// A timeline's clips as both planners see them: each file looked at once (dead footage, who's in
/// shot, what it looks like, and its sound for the trim; all cached), and the clips grouped into scenes.
private struct Footage {
    let items: [HighlightItem]
    let st: Settings
    var files: [String: FileInfo] = [:]
    var audio: [String: (AudioFeatures, Float)] = [:]   // sound and its quiet level, per file (trim only)
    var scenes: [[Int]] = []
    var problems: [String] = []

    init(_ items: [HighlightItem], _ st: Settings, sound: Bool = false, progress: @escaping (String, Double) -> Void) {
        self.items = items
        self.st = st
        // 1. Look at each file once.
        var paths: [String] = []
        for item in items where !paths.contains(item.path) { paths.append(item.path) }
        let stages = sound ? 4.0 : 3.0
        for (n, path) in paths.enumerated() {
            let name = (path as NSString).lastPathComponent
            let part = { (stage: Double, p: Double) in progress(name, (Double(n) + (stage + p) / stages) / Double(paths.count)) }
            guard FileManager.default.fileExists(atPath: path) else {
                problems.append("\(name) (file not found)")
                continue
            }
            do {
                let f = try features(path, st) { part(0, $0) }
                let track = try? cachedTrack(path, aspect: 0.5625) { part(1, $0) }
                let prints = try cachedPrints(path) { part(2, $0) }
                if sound, let a = (try? cachedAudio(path, progress: { part(3, $0) })) ?? nil, !a.db.isEmpty {
                    audio[path] = (a, voiceFloor(a))
                }
                // Long still stretches with someone in shot or talking aren't dead footage (interviews, tripod shots).
                let bad = findBad(f, st) { a, b, featureless in reasonToKeepStill(path, a, b, featureless: featureless) }
                files[path] = FileInfo(features: f, bad: bad, track: track, prints: prints, date: recordingDate(path))
            } catch {
                problems.append("\(name) (\((error as? Failure)?.description ?? error.localizedDescription))")
            }
        }
        let files = self.files
        let usable = items.indices.filter { files[items[$0].path] != nil }
        guard !usable.isEmpty else { return }

        // 2. Scenes, in timeline order: a new one starts after a long pause between recordings,
        //    or a shorter pause plus a clear change of look.
        var vectors: [Int: [Float]] = [:]
        for i in usable {
            let p = files[items[i].path]!.prints
            let inside = p.times.indices.filter { p.times[$0] >= items[i].start - 0.5 && p.times[$0] <= items[i].end + 0.5 }
            vectors[i] = meanVector(inside.isEmpty ? p.vectors : inside.map { p.vectors[$0] })
        }
        /// Minutes between the end of one recording and the start of the next (nil without recording times).
        func pause(_ a: Int, _ b: Int) -> Double? {
            let fa = items[a].path, fb = items[b].path
            if fa == fb { return 0 }
            guard let da = files[fa]!.date, let db = files[fb]!.date else { return nil }
            return max(0, db.timeIntervalSince(da) - files[fa]!.features.duration) / 60
        }
        func look(_ scene: [Int]) -> [Float] { meanVector(scene.map { vectors[$0]! })! }
        var scenes: [[Int]] = []
        for i in usable {
            guard let last = scenes.last?.last else { scenes.append([i]); continue }
            let change = 1 - similarity(look(scenes[scenes.count - 1]), vectors[i]!)
            let starts: Bool
            if let gap = pause(last, i) {
                starts = gap > st.sceneGapMinutes || (gap > st.sceneShortGapMinutes && change > st.sceneLookChange)
            } else {
                starts = change > st.sceneLookChange + 0.1   // no recording times: go by look alone
            }
            if starts { scenes.append([i]) } else { scenes[scenes.count - 1].append(i) }
        }
        // A "scene" that's a single clip joins the neighbour it looks more like, unless a long pause separates them.
        var merged = true
        while merged && scenes.count > 1 {
            merged = false
            for s in scenes.indices where Set(scenes[s].map { items[$0].path }).count == 1 {
                var best: (Int, Float)? = nil
                for n in [s - 1, s + 1] where n >= 0 && n < scenes.count {
                    let gap = n < s ? pause(scenes[n].last!, scenes[s].first!) : pause(scenes[s].last!, scenes[n].first!)
                    if let gap, gap > st.sceneGapMinutes { continue }
                    let sim = similarity(look(scenes[n]), look(scenes[s]))
                    if best == nil || sim > best!.1 { best = (n, sim) }
                }
                if let (n, _) = best {
                    scenes[n] = (scenes[n] + scenes[s]).sorted()
                    scenes.remove(at: s)
                    merged = true
                    break
                }
            }
        }
        self.scenes = scenes
    }

    /// The end of item i's part of its file (an item can run past a file that's shorter than Resolve thinks).
    func end(_ i: Int) -> Double { min(items[i].end, files[items[i].path]!.features.duration) }

    /// Item i's stretches outside dead footage, in seconds into its file.
    func good(_ i: Int) -> [(Double, Double)] {
        var good = [(items[i].start, end(i))]
        for b in files[items[i].path]!.bad {
            good = good.flatMap { r -> [(Double, Double)] in
                if b.end <= r.0 || b.start >= r.1 { return [r] }
                return [(r.0, b.start), (b.end, r.1)].filter { $0.1 - $0.0 > 0.01 }
            }
        }
        return good
    }

    static let kindWeight: [String: Double] = ["face": 1, "group": 1, "person": 0.75, "salient": 0.35, "none": 0.1]

    /// A shot from item i between a and b (seconds into its file), in scene s, scored on sharpness,
    /// steadiness, who's in shot and a bit of action.
    func shot(_ i: Int, _ a: Double, _ b: Double, _ s: Int) -> Shot {
        let info = files[items[i].path]!
        let fs = within(info.features.samples, a, b) { $0.t }
        let sharp = fs.map { Double($0.sharp) }.sorted()
        let speed = fs.map { hypot(Double($0.dx) / Double(SW), Double($0.dy) / Double(SH)) * st.samplesPerSecond }
        let change = fs.map { Double(max(0, $0.change)) }
        let kinds = within(info.track?.samples ?? [], a, b) { $0.t }.map { $0.kind }
        let p = info.prints
        let printIndices = Array(p.times.indices)
        let near = within(printIndices, a - 0.5, b + 0.5) { p.times[$0] }
        let nearest = min(firstIndex(printIndices, atOrAfter: (a + b) / 2) { p.times[$0] }, p.times.count - 1)
        let vector = meanVector(near.map { p.vectors[$0] }) ?? p.vectors[nearest]
        // Each part scaled so ordinary footage lands mid-range and only the best scores near 1.
        let sharpness = sharp.isEmpty ? 0 : min(1, sharp[sharp.count / 2] / 900)
        let steadiness = speed.isEmpty ? 0.5 : 1 - min(1, speed.reduce(0, +) / Double(speed.count) / 0.5)
        let subject = kinds.isEmpty ? 0.3 : kinds.map { Footage.kindWeight[$0] ?? 0.1 }.reduce(0, +) / Double(kinds.count)
        let action = change.isEmpty ? 0 : min(1, change.reduce(0, +) / Double(change.count) / 15)
        let score = 0.35 * sharpness + 0.25 * steadiness + 0.3 * subject + 0.1 * action
        return Shot(item: i, start: a, end: b, scene: s, score: score, vector: vector,
                    face: kinds.contains("face") || kinds.contains("group"), size: shotSize(info.track?.samples ?? [], a, b, st))
    }
}

/// `shotSeconds` nil picks the length from the reel length.
func planHighlight(_ items: [HighlightItem], seconds: Double, shotSeconds: Double? = nil, settings st: Settings,
                   progress: @escaping (String, Double) -> Void) -> HighlightPlan {
    var plan = HighlightPlan()
    let footage = Footage(items, st, progress: progress)
    plan.problems = footage.problems
    let scenes = footage.scenes
    guard !scenes.isEmpty else { return plan }
    plan.scenes = scenes

    // 3. Candidate shots: every stretch of shot length (in half-shot steps) outside dead footage.
    // As many shots as fit at about the asked-for length, each an equal share of the reel, so the
    // reel adds up to exactly its length (45 seconds of ~2s shots is 23 shots of 1.96s, not 46s).
    let total = max(1, Int((seconds / (shotSeconds ?? shotLength(for: seconds))).rounded()))
    let length = seconds / Double(total)
    plan.target = total
    func makeShot(_ i: Int, _ a: Double, _ b: Double, _ s: Int) -> Shot { footage.shot(i, a, b, s) }
    var candidates = Array(repeating: [Shot](), count: scenes.count)
    for (s, members) in scenes.enumerated() {
        for i in members {
            for r in footage.good(i) where r.1 - r.0 >= length {
                var a = r.0
                while a + length <= r.1 + 0.001 {
                    candidates[s].append(makeShot(i, a, a + length, s))
                    a += length / 2
                }
            }
        }
    }

    // 4. Equal shares per scene; a scene that runs out of good, different-looking shots hands its
    //    leftover share to the scenes with the fewest shots so far. Long reels can need more than
    //    the strictest picks allow, so the rules loosen in steps only if the reel isn't full yet.
    let k = scenes.count
    var wanted = Array(repeating: total / k, count: k)
    let byDepth = (0..<k).sorted { candidates[$0].count > candidates[$1].count }
    for s in byDepth.prefix(total % k) { wanted[s] += 1 }
    var chosen: [Shot] = []
    var got = Array(repeating: 0, count: k)
    var taken = candidates.map { [Bool](repeating: false, count: $0.count) }
    var closest = candidates.map { [Float](repeating: 0, count: $0.count) }   // most similar chosen shot so far
    var picked: [Int: [(Double, Double)]] = [:]                                 // chosen stretches per clip
    let sizeKinds = ShotSize.allCases.count + 1                                // the last counts unmeasured shots
    func sizeIndex(_ shot: Shot) -> Int { shot.size?.rawValue ?? ShotSize.allCases.count }
    var sizesInScene = Array(repeating: [Int](repeating: 0, count: sizeKinds), count: scenes.count)
    var sizesInReel = [Int](repeating: 0, count: sizeKinds)
    let passes: [(minScore: Double, duplicate: Float, spacing: Double)] = [
        (0.3, st.duplicateSimilarity, length),   // the best, all different, spread out
        (0.2, 0.97, 0),                          // similar-looking moments allowed
        (0, 2, 0),                               // anything that isn't dead footage
    ]
    func accept(_ shot: Shot) {
        chosen.append(shot)
        picked[shot.item, default: []].append((shot.start, shot.end))
        got[shot.scene] += 1
        sizesInScene[shot.scene][sizeIndex(shot)] += 1
        sizesInReel[sizeIndex(shot)] += 1
        for t in candidates.indices {
            for d in candidates[t].indices where !taken[t][d] {
                closest[t][d] = max(closest[t][d], similarity(shot.vector, candidates[t][d].vector))
            }
        }
    }
    func pick(_ s: Int, _ rule: (minScore: Double, duplicate: Float, spacing: Double)) -> Bool {
        var best = [(Int, Double)?](repeating: nil, count: sizeKinds)   // the best candidate of each size
        for (c, shot) in candidates[s].enumerated() where !taken[s][c] && shot.score >= rule.minScore {
            if closest[s][c] > rule.duplicate { continue }   // looks the same as one already in
            // Never the same moment twice, and (strictest pass) a shot's length between picks from one clip.
            let others = picked[shot.item] ?? []
            if others.contains(where: { $0.0 < shot.end + rule.spacing && shot.start < $0.1 + rule.spacing }) { continue }
            let value = shot.score - 0.6 * Double(max(0, closest[s][c] - 0.6)) / 0.4 - 0.15 * Double(others.count)
            let z = sizeIndex(shot)
            if best[z] == nil || value > best[z]!.1 { best[z] = (c, value) }
        }
        // Variety of shot sizes: of the sizes whose best moment is nearly as good as the best overall,
        // take the one this scene has fewest of so far (then the reel), so a scene gets close-ups,
        // medium shots and wides when it has them. Shots with no one in them aren't sought out
        // (they're mostly empty set between takes); one goes in only as the best moment anyway.
        guard let top = best.compactMap({ $0?.1 }).max() else { return false }
        let options = best.indices.filter { z in
            guard let b = best[z] else { return false }
            return b.1 >= top || (z != ShotSize.nobody.rawValue && b.1 >= top - st.sizeVarietyLeeway)
        }
        let z = options.min { (sizesInScene[s][$0], sizesInReel[$0], -best[$0]!.1) < (sizesInScene[s][$1], sizesInReel[$1], -best[$1]!.1) }!
        let c = best[z]!.0
        taken[s][c] = true
        accept(candidates[s][c])
        return true
    }
    // Marked shots go in first, even over dead footage, since someone chose them: centred on a
    // marker, or a marked clip's best moment. They count toward their scene's share.
    var marked: [Shot] = []
    for (s, members) in scenes.enumerated() {
        for i in members {
            let item = items[i]
            let end = footage.end(i)
            let span = min(length, end - item.start)
            guard span > 0.05 else { continue }
            for m in item.marks where m >= item.start - 0.05 && m <= end + 0.05 {
                let a = max(item.start, min(end - span, m - span / 2))
                var shot = makeShot(i, a, a + span, s)
                shot.marked = true
                if !marked.contains(where: { $0.item == i && $0.start < shot.end && shot.start < $0.end }) { marked.append(shot) }
            }
            if item.keep && !marked.contains(where: { $0.item == i }) {
                let middle = item.start + (end - item.start - span) / 2
                var shot = candidates[s].filter { $0.item == i }.max { $0.score < $1.score } ?? makeShot(i, middle, middle + span, s)
                shot.marked = true
                marked.append(shot)
            }
        }
    }
    marked.sort { ($0.item, $0.start) < ($1.item, $1.start) }
    if marked.count > total {   // more marked than fits: an even spread through the timeline
        plan.markedDropped = marked.count - total
        marked = (0..<total).map { marked[$0 * marked.count / total] }
    }
    for shot in marked { accept(shot) }
    for (pass, rule) in passes.enumerated() where chosen.count < total {
        let before = chosen.count
        defer { if pass > 0 { plan.relaxed += chosen.count - before } }
        var owed = (0..<k).map { max(0, wanted[$0] - got[$0]) }
        var moved = true
        while chosen.count < total && moved {
            moved = false
            for s in 0..<k where owed[s] > 0 && chosen.count < total {
                if pick(s, rule) { owed[s] -= 1; moved = true } else { owed[s] = 0 }
            }
        }
        while chosen.count < total {
            guard (0..<k).sorted(by: { got[$0] < got[$1] }).contains(where: { pick($0, rule) }) else { break }
        }
    }
    plan.shots = chosen.sorted { ($0.item, $0.start) < ($1.item, $1.start) }
    plan.wanted = wanted
    plan.got = got
    return plan
}

/// "No limit (trim)": all the usable footage except repeats, in shoot order. Each stretch outside dead
/// footage splits into moments where the picture stays much the same. A moment that looks like a better
/// one already kept, at the same shot size, is a repeat and goes; a picture that holds for longer than
/// trim_max_seconds keeps only its best part. Talking stays whole (there's no telling what's said
/// without transcribing), and so does anything marked green: a green clip all of it, a green marker
/// the moment it's in (or, in dead footage, the dead stretch it touches, as in Cut Bad Footage).
func planTrim(_ items: [HighlightItem], settings st: Settings, progress: @escaping (String, Double) -> Void) -> HighlightPlan {
    var plan = HighlightPlan()
    let footage = Footage(items, st, sound: true, progress: progress)
    plan.problems = footage.problems
    let scenes = footage.scenes
    guard !scenes.isEmpty else { return plan }
    plan.scenes = scenes
    var stats = TrimStats()
    let minMoment = 1.5   // seconds; a moment isn't split shorter than this

    struct Moment { var shot: Shot; var keep: Bool; var talking: Bool }
    var moments: [Moment] = []
    func talking(_ i: Int, _ a: Double, _ b: Double) -> Bool {
        guard let (audio, floor) = footage.audio[items[i].path], let v = voicedFraction(audio, floor, a, b) else { return false }
        return v >= st.trimTalking
    }
    for (s, members) in scenes.enumerated() {
        for i in members {
            let item = items[i], end = footage.end(i)
            guard end > item.start + 0.01 else { continue }
            stats.timeline += end - item.start
            if item.keep {   // a green clip stays as it is on the timeline
                var shot = footage.shot(i, item.start, end, s)
                shot.marked = true
                moments.append(Moment(shot: shot, keep: true, talking: false))
                continue
            }
            let marks = item.marks.filter { $0 >= item.start - 0.05 && $0 <= end + 0.05 }
            let good = footage.good(i)
            stats.dead += (end - item.start) - good.reduce(0) { $0 + $1.1 - $1.0 }
            for b in footage.files[item.path]!.bad {
                let a0 = max(item.start, b.start), b0 = min(end, b.end)
                guard b0 > a0 + 0.01, marks.contains(where: { $0 >= a0 - 0.05 && $0 <= b0 + 0.05 }) else { continue }
                var shot = footage.shot(i, a0, b0, s)
                shot.marked = true
                moments.append(Moment(shot: shot, keep: true, talking: false))
                stats.dead -= b0 - a0
            }
            let p = footage.files[item.path]!.prints
            for (a, b) in good {
                guard b - a >= st.minGoodSeconds else { stats.dead += b - a; continue }
                // Split where the picture has changed from how the moment began.
                var cuts = [a]
                var anchor: [Float]? = nil
                for j in p.times.indices where p.times[j] >= a && p.times[j] < b {
                    let t = p.times[j]
                    guard let first = anchor else { anchor = p.vectors[j]; continue }
                    if t - cuts.last! >= minMoment && b - t >= minMoment && similarity(first, p.vectors[j]) < 1 - st.trimMomentChange {
                        cuts.append(t)
                        anchor = p.vectors[j]
                    }
                }
                cuts.append(b)
                for (m0, m1) in zip(cuts, cuts.dropFirst()) {
                    let marked = marks.contains { $0 >= m0 - 0.05 && $0 <= m1 + 0.05 }
                    let talk = !marked && talking(i, m0, m1)
                    var shot = footage.shot(i, m0, m1, s)
                    shot.marked = marked
                    // A picture that holds too long keeps its best part (tried in 1-second steps).
                    if !marked && !talk && m1 - m0 > st.trimMaxSeconds {
                        var best = footage.shot(i, m0, m0 + st.trimMaxSeconds, s)
                        var t = m0 + 1
                        while t + st.trimMaxSeconds <= m1 + 0.001 {
                            let c = footage.shot(i, t, t + st.trimMaxSeconds, s)
                            if c.score > best.score { best = c }
                            t += 1
                        }
                        stats.held += (m1 - m0) - st.trimMaxSeconds
                        shot = best
                    }
                    moments.append(Moment(shot: shot, keep: marked || talk, talking: talk))
                }
            }
        }
    }

    // Repeats, best first: a moment goes if it looks like one kept already, at the same shot size
    // (a close-up and a wide of the same thing aren't repeats). Marked and talking moments always stay.
    let order = moments.indices.sorted {
        (moments[$0].keep ? 1 : 0, moments[$0].shot.score) > (moments[$1].keep ? 1 : 0, moments[$1].shot.score)
    }
    var kept: [Moment] = []
    for m in order {
        let shot = moments[m].shot
        if !moments[m].keep, let like = kept.first(where: { k in
            (k.shot.size == nil || shot.size == nil || k.shot.size == shot.size)
                && similarity(k.shot.vector, shot.vector) > st.trimRepeatSimilarity }) {
            stats.repeats += 1
            stats.repeatSeconds += shot.end - shot.start
            stats.pairs.append((shot, like.shot))
            continue
        }
        kept.append(moments[m])
    }
    // Kept moments that meet in a clip join up again, so the trim only cuts where something went.
    var pieces: [Moment] = []
    for m in kept.sorted(by: { ($0.shot.item, $0.shot.start) < ($1.shot.item, $1.shot.start) }) {
        if var last = pieces.last, last.shot.item == m.shot.item, m.shot.start <= last.shot.end + 0.05 {
            if m.shot.end - m.shot.start > last.shot.end - last.shot.start { last.shot.size = m.shot.size }
            last.shot.end = max(last.shot.end, m.shot.end)
            last.shot.score = max(last.shot.score, m.shot.score)
            last.shot.face = last.shot.face || m.shot.face
            last.shot.marked = last.shot.marked || m.shot.marked
            last.talking = last.talking || m.talking
            pieces[pieces.count - 1] = last
        } else {
            pieces.append(m)
        }
    }
    stats.talking = pieces.filter { $0.talking }.count
    plan.shots = pieces.map { $0.shot }
    plan.target = pieces.count
    plan.got = scenes.indices.map { s in pieces.filter { $0.shot.scene == s }.count }
    plan.wanted = plan.got
    plan.trim = stats
    return plan
}

// MARK: Commands

/// Plans a reel for the Resolve script. Job lines: id <tab> path <tab> start <tab> end (seconds into the
/// file), optionally <tab> marks: "keep" and/or marked moments in seconds, comma separated ("keep,12.5,30").
/// `seconds` nil: a trim ("No limit"), every usable moment except repeats.
func highlightJob(jobPath: String, resultPath: String, seconds: Double?, shotSeconds: Double?, ui: Bool) {
    guard let job = try? String(contentsOfFile: jobPath, encoding: .utf8) else {
        FileHandle.standardError.write("can't read \(jobPath)\n".data(using: .utf8)!)
        exit(1)
    }
    let items = job.split(separator: "\n").compactMap { line -> HighlightItem? in
        let p = line.split(separator: "\t", omittingEmptySubsequences: false).map(String.init)
        guard p.count >= 4, let a = Double(p[2]), let b = Double(p[3]) else { return nil }
        var item = HighlightItem(id: p[0], path: p[1], start: a, end: b)
        if p.count >= 5 {
            let marks = p[4].split(separator: ",").map(String.init)
            item.keep = marks.contains("keep")
            item.marks = marks.compactMap { Double($0) }
        }
        return item
    }
    if ui { NSApplication.shared.setActivationPolicy(.accessory) }
    let window: ProgressWindow? = ui ? ProgressWindow() : nil
    window?.title.stringValue = "Choosing the best moments…"
    window?.panel.title = "Make Highlight Reel"
    let work = {
        let progress = { (name: String, part: Double) in
            if window?.cancelled == true { exit(2) }
            guard let window else { return }
            DispatchQueue.main.async {
                if !window.cancelled { window.detail.stringValue = "Looking at \(name)" }
                window.bar.doubleValue = part
            }
        }
        let plan = seconds.map { planHighlight(items, seconds: $0, shotSeconds: shotSeconds, settings: Settings.load(), progress: progress) }
            ?? planTrim(items, settings: Settings.load(), progress: progress)
        var out = "TARGET\t\(plan.target)\n"
        for (s, members) in plan.scenes.enumerated() {
            out += "SCENE\t\(s + 1)\t\(plan.wanted[s])\t\(plan.got[s])\t" + members.map { items[$0].id }.joined(separator: " ") + "\n"
        }
        for shot in plan.shots {
            out += String(format: "SHOT\t%@\t%.4f\t%.4f\t%d\t%.2f\t%@\t%@\t%@\n", items[shot.item].id, shot.start, shot.end,
                          shot.scene + 1, shot.score, shot.face ? "face" : "-", shot.marked ? "marked" : "-",
                          shot.size?.name ?? "-")
        }
        for problem in plan.problems { out += "PROBLEM\t\(problem)\n" }
        if plan.relaxed > 0 { out += "RELAXED\t\(plan.relaxed)\n" }
        if plan.markedDropped > 0 { out += "MARKED_DROPPED\t\(plan.markedDropped)\n" }
        if let t = plan.trim {
            out += String(format: "TRIM\t%.2f\t%.2f\t%d\t%.2f\t%.2f\t%d\n", t.timeline, t.dead, t.repeats, t.repeatSeconds,
                          t.held, t.talking)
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

/// Asks a question with buttons; prints the number of the button pressed (1 = first), or 0 if closed.
func choose(_ title: String, _ message: String, _ buttons: [String]) {
    NSApplication.shared.setActivationPolicy(.accessory)
    NSApplication.shared.activate(ignoringOtherApps: true)
    let a = NSAlert()
    a.messageText = title
    a.informativeText = message
    for b in buttons { a.addButton(withTitle: b) }
    let response = a.runModal().rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue + 1
    print(response >= 1 && response <= buttons.count ? response : 0)
}

/// Contact sheet for checking a reel by eye: one row per scene, chosen shots first (green),
/// then a frame from each clip in the scene (grey).
func highlightSheet(_ outPath: String, seconds: Double?, shotSeconds: Double?, _ paths: [String]) {
    let items = paths.enumerated().map { HighlightItem(id: "\($0.offset + 1)", path: $0.element, start: 0, end: 1e9) }
    guard let seconds else { return trimSheet(outPath, items) }
    let plan = planHighlight(items, seconds: seconds, shotSeconds: shotSeconds, settings: Settings.load()) { _, _ in }
    let tw = 120, th = 68, nameW = 150, rowH = th + 22
    let cols = plan.scenes.map { members in plan.shots.filter { $0.scene == plan.scenes.firstIndex(of: members)! }.count + members.count }.max() ?? 1
    let width = nameW + (cols + 1) * (tw + 4), height = plan.scenes.count * rowH + 20
    let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
    ctx.setFillColor(NSColor.white.cgColor)
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    let font = [NSAttributedString.Key.font: NSFont.systemFont(ofSize: 10)]
    func frame(_ path: String, _ t: Double) -> CGImage? {
        let gen = AVAssetImageGenerator(asset: AVURLAsset(url: URL(fileURLWithPath: path)))
        gen.maximumSize = CGSize(width: tw * 2, height: th * 2)
        return try? gen.copyCGImage(at: CMTime(seconds: t, preferredTimescale: 600), actualTime: nil)
    }
    for (s, members) in plan.scenes.enumerated() {
        let y = height - 20 - (s + 1) * rowH + 16
        "Scene \(s + 1): \(plan.got[s]) of \(plan.wanted[s])".draw(at: NSPoint(x: 4, y: y + th / 2), withAttributes: font)
        var x = nameW
        for shot in plan.shots where shot.scene == s {
            ctx.setFillColor(NSColor.systemGreen.cgColor)
            ctx.fill(CGRect(x: x - 2, y: y - 2, width: tw + 4, height: th + 4))
            if let img = frame(items[shot.item].path, (shot.start + shot.end) / 2) { ctx.draw(img, in: CGRect(x: x, y: y, width: tw, height: th)) }
            let clip = String(((items[shot.item].path as NSString).lastPathComponent as NSString).deletingPathExtension.suffix(4))
            (clip + String(format: " %.1fs %.2f %@", shot.start, shot.score, shot.size?.name ?? "?"))
                .draw(at: NSPoint(x: x, y: y - 14), withAttributes: font)
            x += tw + 4
        }
        x += tw / 2
        for i in members {
            if let img = frame(items[i].path, 1.0) { ctx.draw(img, in: CGRect(x: x, y: y, width: tw / 2, height: th / 2)) }
            String(((items[i].path as NSString).lastPathComponent as NSString).deletingPathExtension.suffix(4))
                .draw(at: NSPoint(x: x, y: y + th / 2 + 2), withAttributes: font)
            x += tw / 2 + 4
        }
    }
    let total = plan.shots.reduce(0) { $0 + $1.end - $1.start }
    String(format: "%d shots, %.1fs, %d scenes   %@", plan.shots.count, total, plan.scenes.count, plan.problems.joined(separator: "; "))
        .draw(at: NSPoint(x: 4, y: height - 16), withAttributes: font)
    let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.jpeg" as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
    CGImageDestinationFinalize(dest)
}

/// Contact sheet for checking a trim by eye: the kept pieces in order (10 to a row, border = scene),
/// then each repeat that went (red) beside the kept moment it looked like (green).
func trimSheet(_ outPath: String, _ items: [HighlightItem]) {
    let plan = planTrim(items, settings: Settings.load()) { _, _ in }
    let t = plan.trim ?? TrimStats()
    let tw = 144, th = 81, cellW = tw + 8, cellH = th + 26, perRow = 10
    let pairs = Array(t.pairs.prefix(60))
    let keptRows = (plan.shots.count + perRow - 1) / perRow, pairRows = (pairs.count + 4) / 5
    let width = perRow * cellW + 8, height = 40 + (keptRows + pairRows) * cellH + 30
    let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
    ctx.setFillColor(NSColor.white.cgColor)
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    let font = [NSAttributedString.Key.font: NSFont.systemFont(ofSize: 10)]
    let sceneColors: [NSColor] = [.systemBlue, .systemOrange, .systemPurple, .systemYellow, .systemTeal, .systemPink, .brown, .systemIndigo]
    func cell(_ shot: Shot, _ col: Int, _ row: Int, _ border: NSColor) {
        let x = 4 + col * cellW, y = height - 40 - (row + 1) * cellH + 18
        ctx.setFillColor(border.cgColor)
        ctx.fill(CGRect(x: x, y: y, width: tw + 6, height: th + 6))
        let gen = AVAssetImageGenerator(asset: AVURLAsset(url: URL(fileURLWithPath: items[shot.item].path)))
        gen.maximumSize = CGSize(width: tw * 2, height: th * 2)
        if let img = try? gen.copyCGImage(at: CMTime(seconds: (shot.start + shot.end) / 2, preferredTimescale: 600), actualTime: nil) {
            ctx.draw(img, in: CGRect(x: x + 3, y: y + 3, width: tw, height: th))
        }
        let clip = String(((items[shot.item].path as NSString).lastPathComponent as NSString).deletingPathExtension.suffix(4))
        (clip + String(format: " %.0f+%.1fs %.2f %@%@", shot.start, shot.end - shot.start, shot.score, shot.size?.name ?? "?",
                       shot.marked ? " M" : "")).draw(at: NSPoint(x: x, y: y - 14), withAttributes: font)
    }
    for (n, shot) in plan.shots.enumerated() { cell(shot, n % perRow, n / perRow, sceneColors[shot.scene % sceneColors.count]) }
    for (n, pair) in pairs.enumerated() {
        cell(pair.dropped, (n % 5) * 2, keptRows + n / 5, .systemRed)
        cell(pair.like, (n % 5) * 2 + 1, keptRows + n / 5, .systemGreen)
    }
    let kept = plan.shots.reduce(0) { $0 + $1.end - $1.start }
    String(format: "Trim: %d pieces, %.0fs of %.0fs.  Cut: dead %.0fs, %d repeats %.0fs, held %.0fs.  Talking kept: %d.  %@",
           plan.shots.count, kept, t.timeline, t.dead, t.repeats, t.repeatSeconds, t.held, t.talking,
           plan.problems.joined(separator: "; ")).draw(at: NSPoint(x: 4, y: height - 16), withAttributes: font)
    let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.jpeg" as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
    CGImageDestinationFinalize(dest)
}

/// The pop-up opens while Resolve is still the app in front, so its tick boxes and menus take the
/// first click instead of spending it on bringing the pop-up forward.
private final class FirstClickCheckbox: NSButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}
private final class FirstClickPopUp: NSPopUpButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

/// Asks several questions at once. Fields look like "Label=Option A|*Option B" (a drop-down menu;
/// * marks the one selected to start with) or "check:Label" / "*check:Label" (a tick box, * = ticked);
/// "button:Label" adds a button between OK and Cancel. On OK it prints, one per line, the chosen
/// option number (1 = first) for each menu, then "check:1" or "check:0" for each tick box; on an
/// extra button it prints "pressed:Label"; on Cancel nothing.
private func buildForm(_ title: String, _ message: String, _ args: [String]) -> (NSAlert, [NSPopUpButton], [NSButton], [String]) {
    let isCheck = { (a: String) in a.hasPrefix("check:") || a.hasPrefix("*check:") }
    let fields = args.filter { !$0.hasPrefix("button:") && !isCheck($0) }
    let checks = args.filter(isCheck)
    let extras = args.filter { $0.hasPrefix("button:") }.map { String($0.dropFirst("button:".count)) }
    let alert = NSAlert()
    alert.messageText = title
    alert.informativeText = message
    alert.addButton(withTitle: "OK")
    for extra in extras { alert.addButton(withTitle: extra) }
    alert.addButton(withTitle: "Cancel")
    let rowHeight = 32, checkHeight = 40
    let view = NSView(frame: NSRect(x: 0, y: 0, width: 300, height: fields.count * rowHeight + checks.count * checkHeight))
    var boxes: [NSButton] = []
    for (i, check) in checks.enumerated() {
        let box = FirstClickCheckbox()
        box.setButtonType(.switch)
        box.title = String(check.drop { $0 == "*" }.dropFirst("check:".count))
        box.state = check.hasPrefix("*") ? .on : .off
        // Room for a two-line label.
        box.frame = NSRect(x: 0, y: (checks.count - 1 - i) * checkHeight, width: 300, height: checkHeight - 4)
        if let cell = box.cell as? NSButtonCell { cell.wraps = true; cell.lineBreakMode = .byWordWrapping }
        view.addSubview(box)
        boxes.append(box)
    }
    var menus: [NSPopUpButton] = []
    for (i, field) in fields.enumerated() {
        let parts = field.split(separator: "=", maxSplits: 1).map(String.init)
        let y = checks.count * checkHeight + (fields.count - 1 - i) * rowHeight
        let label = NSTextField(labelWithString: parts[0])
        label.frame = NSRect(x: 0, y: y + 6, width: 100, height: 18)
        let menu = FirstClickPopUp(frame: NSRect(x: 104, y: y, width: 190, height: 28), pullsDown: false)
        for (k, option) in (parts.count > 1 ? parts[1] : "").split(separator: "|").map(String.init).enumerated() {
            menu.addItem(withTitle: option.hasPrefix("*") ? String(option.dropFirst()) : option)
            if option.hasPrefix("*") { menu.selectItem(at: k) }
        }
        view.addSubview(label)
        view.addSubview(menu)
        menus.append(menu)
    }
    alert.accessoryView = view
    return (alert, menus, boxes, extras)
}

func form(_ title: String, _ message: String, _ args: [String]) {
    NSApplication.shared.setActivationPolicy(.accessory)
    NSApplication.shared.activate(ignoringOtherApps: true)
    let (alert, menus, boxes, extras) = buildForm(title, message, args)
    let button = alert.runModal().rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue
    if button == 0 {
        for menu in menus { print(menu.indexOfSelectedItem + 1) }
        for box in boxes { print(box.state == .on ? "check:1" : "check:0") }
    } else if button <= extras.count {
        print("pressed:" + extras[button - 1])
    }
}

/// Draws the form to a PNG instead of showing it (for checking its layout).
func formSheet(_ outPath: String, _ title: String, _ message: String, _ args: [String]) {
    NSApplication.shared.setActivationPolicy(.accessory)
    let (alert, _, _, _) = buildForm(title, message, args)
    alert.layout()
    guard let view = alert.window.contentView, let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
    view.cacheDisplay(in: view.bounds, to: rep)
    try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: outPath))
}
