// Dead air and "um"s for "Cut Dead Air from Timeline", found from the sound alone (no
// transcription): quiet stretches relative to each clip's own speech level, and filled pauses,
// which are voiced, unusually steady in pitch and tone, and longer than a normal syllable.

import Accelerate
import AppKit
import AVFoundation

let audioVersion = "a2"
let audioRate = 16000.0
let audioHop = 0.01                 // seconds between analysis frames
private let frameLength = 480       // 30 ms at 16 kHz
private let hopLength = 160         // 10 ms

struct AudioFeatures {
    var duration: Double
    var db: [Float]        // loudness per frame, dBFS
    var pitch: [Float]     // fundamental frequency in Hz, 0 when not voiced
    var voicing: [Float]   // 0-1, how periodic the frame is
    var flux: [Float]      // how much the tone colour changed since the last frame
    var centroid: [Float]  // brightness of the frame, Hz
}

func readMonoAudio(_ path: String, progress: (Double) -> Void) throws -> (samples: [Float], duration: Double)? {
    let asset = AVURLAsset(url: URL(fileURLWithPath: path))
    guard let track = try wait({ try await asset.loadTracks(withMediaType: .audio) }).first else { return nil }
    let duration = try wait { try await asset.load(.duration) }.seconds
    let reader = try AVAssetReader(asset: asset)
    let output = AVAssetReaderTrackOutput(track: track, outputSettings: [
        AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: audioRate, AVNumberOfChannelsKey: 1,
        AVLinearPCMBitDepthKey: 32, AVLinearPCMIsFloatKey: true, AVLinearPCMIsNonInterleaved: false,
    ])
    reader.add(output)
    guard reader.startReading() else { throw Failure(reader.error?.localizedDescription ?? "can't read the sound") }
    var samples: [Float] = []
    samples.reserveCapacity(Int(duration * audioRate) + 16000)
    while let sb = output.copyNextSampleBuffer() {
        guard let block = CMSampleBufferGetDataBuffer(sb) else { continue }
        var length = 0
        var pointer: UnsafeMutablePointer<Int8>? = nil
        guard CMBlockBufferGetDataPointer(block, atOffset: 0, lengthAtOffsetOut: nil, totalLengthOut: &length,
                                          dataPointerOut: &pointer) == noErr, let pointer else { continue }
        pointer.withMemoryRebound(to: Float.self, capacity: length / 4) {
            samples.append(contentsOf: UnsafeBufferPointer(start: $0, count: length / 4))
        }
        if duration > 0 { progress(min(1, Double(samples.count) / audioRate / duration)) }
    }
    return (samples, duration)
}

func measureAudio(_ samples: [Float], duration: Double) -> AudioFeatures {
    let frames = max(0, (samples.count - frameLength) / hopLength)
    var f = AudioFeatures(duration: duration, db: [], pitch: [], voicing: [], flux: [], centroid: [])
    f.db.reserveCapacity(frames)
    let fftLength = 512, log2n = vDSP_Length(9)
    let fft = vDSP.FFT(log2n: log2n, radix: .radix2, ofType: DSPSplitComplex.self)!
    let window = vDSP.window(ofType: Float.self, usingSequence: .hanningDenormalized, count: frameLength, isHalfWindow: false)
    // 16 bands, spaced evenly in log frequency from 100 Hz to 4 kHz.
    let edges: [Int] = (0...16).map { (b: Int) -> Int in
        let hz: Double = 100 * pow(40.0, Double(b) / 16)
        return Int(hz / audioRate * Double(fftLength))
    }
    var previousBands: [Float]? = nil
    let minLag = Int(audioRate / 400), maxLag = Int(audioRate / 70)
    samples.withUnsafeBufferPointer { x in
        var real = [Float](repeating: 0, count: fftLength / 2), imag = [Float](repeating: 0, count: fftLength / 2)
        var buffer = [Float](repeating: 0, count: fftLength)
        for i in 0..<frames {
            let start = i * hopLength
            let frame = UnsafeBufferPointer(rebasing: x[start..<(start + frameLength)])
            // Loudness
            var ms: Float = 0
            vDSP_measqv(frame.baseAddress!, 1, &ms, vDSP_Length(frameLength))
            f.db.append(10 * log10(ms + 1e-10))
            // Pitch: best normalised correlation of the frame with itself shifted by one period.
            let span = frameLength - maxLag
            var e0: Float = 0
            vDSP_svesq(frame.baseAddress!, 1, &e0, vDSP_Length(span))
            var best: Float = 0, bestLag = 0
            if e0 > 1e-7 {
                var r = [Float](repeating: 0, count: maxLag + 2)
                for lag in minLag...maxLag {
                    var c: Float = 0, e1: Float = 0
                    vDSP_dotpr(frame.baseAddress!, 1, frame.baseAddress! + lag, 1, &c, vDSP_Length(span))
                    vDSP_svesq(frame.baseAddress! + lag, 1, &e1, vDSP_Length(span))
                    r[lag] = c / (sqrt(e0 * e1) + 1e-9)
                    best = max(best, r[lag])
                }
                // Two or three periods line up almost as well as one, so take the shortest lag
                // whose peak is nearly as good as the best (otherwise the pitch reads an octave low).
                for lag in (minLag + 1)..<maxLag where r[lag] >= 0.9 * best && r[lag] >= r[lag - 1] && r[lag] >= r[lag + 1] {
                    bestLag = lag
                    best = r[lag]
                    break
                }
            }
            f.voicing.append(max(0, best))
            f.pitch.append(best > 0.6 && bestLag > 0 ? Float(audioRate) / Float(bestLag) : 0)
            // Tone colour: band energies from a windowed FFT.
            for k in 0..<fftLength { buffer[k] = k < frameLength ? frame[k] * window[k] : 0 }
            real.withUnsafeMutableBufferPointer { r in
                imag.withUnsafeMutableBufferPointer { im in
                    var split = DSPSplitComplex(realp: r.baseAddress!, imagp: im.baseAddress!)
                    buffer.withUnsafeBufferPointer { b in
                        b.baseAddress!.withMemoryRebound(to: DSPComplex.self, capacity: fftLength / 2) {
                            vDSP_ctoz($0, 2, &split, 1, vDSP_Length(fftLength / 2))
                        }
                    }
                    fft.forward(input: split, output: &split)
                }
            }
            var power = [Float](repeating: 0, count: fftLength / 2)
            for k in 0..<(fftLength / 2) { power[k] = real[k] * real[k] + imag[k] * imag[k] }
            var bands = [Float](repeating: 0, count: 16)
            var weighted: Float = 0, total: Float = 0
            for b in 0..<16 {
                var s: Float = 0
                for k in max(1, edges[b])..<max(edges[b] + 1, edges[b + 1]) where k < power.count { s += power[k] }
                bands[b] = 10 * log10(s + 1e-10)
            }
            for k in 1..<power.count { weighted += Float(k) * Float(audioRate) / Float(fftLength) * power[k]; total += power[k] }
            f.centroid.append(total > 0 ? weighted / total : 0)
            if let prev = previousBands {
                var d: Float = 0
                for b in 0..<16 { d += abs(bands[b] - prev[b]) }
                f.flux.append(d / 16)
            } else {
                f.flux.append(0)
            }
            previousBands = bands
        }
    }
    return f
}

// MARK: Cache

private func audioCacheFile(_ path: String) -> String? {
    guard let attrs = try? FileManager.default.attributesOfItem(atPath: path),
          let size = attrs[.size] as? NSNumber, let date = attrs[.modificationDate] as? Date else { return nil }
    let key = "\(audioVersion)|\(path)|\(size)|\(date.timeIntervalSince1970)"
    var hash: UInt64 = 0xcbf29ce484222325
    for b in key.utf8 { hash = (hash ^ UInt64(b)) &* 0x100000001b3 }
    return (cacheDir as NSString).appendingPathComponent(String(format: "audio-%016llx.bin", hash))
}

/// Cache layout: duration (Float64), frame count (Int32), then five Float32 arrays.
func cachedAudio(_ path: String, progress: (Double) -> Void) throws -> AudioFeatures? {
    let file = audioCacheFile(path)
    if let file, let data = FileManager.default.contents(atPath: file), data.count >= 12 {
        let parsed: AudioFeatures? = data.withUnsafeBytes { raw in
            let duration = raw.loadUnaligned(fromByteOffset: 0, as: Double.self)
            let n = Int(raw.loadUnaligned(fromByteOffset: 8, as: Int32.self))
            if n == -1 { return AudioFeatures(duration: duration, db: [], pitch: [], voicing: [], flux: [], centroid: []) }
            guard n >= 0, data.count == 12 + 5 * n * 4 else { return nil }
            func array(_ k: Int) -> [Float] { (0..<n).map { raw.loadUnaligned(fromByteOffset: 12 + (k * n + $0) * 4, as: Float.self) } }
            return AudioFeatures(duration: duration, db: array(0), pitch: array(1), voicing: array(2), flux: array(3), centroid: array(4))
        }
        if let parsed { return parsed.db.isEmpty ? nil : parsed }
    }
    let audio = try readMonoAudio(path, progress: { progress($0 * 0.4) })
    var features: AudioFeatures? = nil
    if let audio { features = measureAudio(audio.samples, duration: audio.duration) }
    progress(1)
    if let file {
        var data = Data()
        var duration = features?.duration ?? 0, n = Int32(features?.db.count ?? -1)
        data.append(Data(bytes: &duration, count: 8))
        data.append(Data(bytes: &n, count: 4))
        if let features {
            for a in [features.db, features.pitch, features.voicing, features.flux, features.centroid] {
                a.withUnsafeBytes { data.append(contentsOf: $0) }
            }
        }
        try? FileManager.default.createDirectory(atPath: cacheDir, withIntermediateDirectories: true)
        try? data.write(to: URL(fileURLWithPath: file))
    }
    return features
}

// MARK: Finding dead air and ums

struct AudioCut {
    var start: Double, end: Double
    var reason: String       // "silence" or "um"
}

struct AudioPlan {
    var cuts: [AudioCut] = []
    var speech = true         // false: no clear talking in this clip, so it's left alone
}

private func median(_ v: [Float]) -> Float {
    let s = v.sorted()
    return s.isEmpty ? 0 : s[s.count / 2]
}

func findDeadAir(_ a: AudioFeatures, _ st: Settings, ums: Bool) -> AudioPlan {
    let n = a.db.count
    guard n > 50 else { return AudioPlan(cuts: [], speech: false) }
    let sorted = a.db.sorted()
    let floor = sorted[n / 10], speechLevel = sorted[n * 95 / 100]
    let voicedShare = Double(a.voicing.filter { $0 > 0.6 }.count) / Double(n)
    // Without a clear gap between talking and background (or hardly any voice), it isn't a talking clip.
    guard speechLevel - floor >= 10, voicedShare >= st.speechMinVoiced else { return AudioPlan(cuts: [], speech: false) }
    let threshold = floor + max(6, 0.3 * (speechLevel - floor))

    // Silence: quiet for longer than silence_min_seconds; a little is kept each side so speech isn't clipped.
    var cuts: [AudioCut] = []
    var quiet = a.db.map { $0 < threshold }
    // Short sounds inside a pause don't end it: clicks and breaths (under 50 ms), and anything
    // under 0.4 s that stays well below the speaker's level (background chatter, a car, a cough
    // across the room).
    var i = 0
    while i < n {
        if !quiet[i] {
            var j = i
            while j < n && !quiet[j] { j += 1 }
            let peak = a.db[i..<j].max() ?? 0
            if i > 0 && j < n && (j - i <= 5 || (j - i <= 40 && peak < speechLevel - 15)) {
                for k in i..<j { quiet[k] = true }
            }
            i = j
        } else { i += 1 }
    }
    i = 0
    while i < n {
        guard quiet[i] else { i += 1; continue }
        var j = i
        while j < n && quiet[j] { j += 1 }
        let start = Double(i) * audioHop, end = Double(j) * audioHop
        if end - start >= st.silenceMinSeconds {
            let a0 = i == 0 ? 0 : start + st.silencePadSeconds
            let b0 = j >= n ? a.duration : end - st.silencePadSeconds
            if b0 - a0 >= 0.2 { cuts.append(AudioCut(start: a0, end: b0, reason: "silence")) }
        }
        i = j
    }

    // Ums: stretches where the voice holds one pitch and one tone for longer than a syllable.
    if ums {
        let voicedFlux = a.flux.indices.filter { a.pitch[$0] > 0 && a.db[$0] > threshold }.map { a.flux[$0] }
        let fluxLine = median(voicedFlux) * Float(st.umSteadiness)
        var steady = [Bool](repeating: false, count: n)
        let half = 8   // look 80 ms either side
        for i in half..<max(half, n - half) {
            let window = (i - half)...(i + half)
            let pitches = window.map { a.pitch[$0] }
            guard pitches.allSatisfy({ $0 > 60 }), window.allSatisfy({ a.db[$0] > threshold }) else { continue }
            let semis = pitches.map { 12 * log2($0 / pitches[half]) }
            let mean = semis.reduce(0, +) / Float(semis.count)
            let spread = (semis.map { ($0 - mean) * ($0 - mean) }.reduce(0, +) / Float(semis.count)).squareRoot()
            let flux = window.map { a.flux[$0] }.reduce(0, +) / Float(window.count)
            steady[i] = spread < Float(st.umPitchSpread) && flux < fluxLine
        }
        i = 0
        while i < n {
            guard steady[i] else { i += 1; continue }
            var j = i
            while j < n && steady[j] { j += 1 }
            // The steady test needs 80 ms each side, so the real sound runs a little past the flagged frames.
            let start = max(0, Double(i - half) * audioHop), end = min(a.duration, Double(j + half) * audioHop)
            if end - start >= st.umMinSeconds && end - start <= 2.5 {
                cuts.append(AudioCut(start: start, end: end, reason: "um"))
            }
            i = j
        }
    }

    // Merge overlapping or touching cuts (an um followed by a pause becomes one cut).
    cuts.sort { $0.start < $1.start }
    var merged: [AudioCut] = []
    for c in cuts {
        if var last = merged.last, c.start <= last.end + 0.1 {
            last.end = max(last.end, c.end)
            if c.reason != last.reason && !last.reason.contains(c.reason) { last.reason += " + " + c.reason }
            merged[merged.count - 1] = last
        } else {
            merged.append(c)
        }
    }
    return AudioPlan(cuts: merged, speech: true)
}

// MARK: Debug

/// Prints what would be cut from each file, with both settings.
func audioScan(_ paths: [String]) {
    let st = Settings.load()
    for path in paths {
        let name = (path as NSString).lastPathComponent
        guard let a = try? cachedAudio(path, progress: { _ in }) else { print("== \(name): no sound"); continue }
        let plan = findDeadAir(a, st, ums: true)
        let sorted = a.db.sorted()
        print(String(format: "== %@  %.1fs  floor %.0f dB  speech %.0f dB  voiced %.0f%%  %@", name, a.duration,
                     sorted[sorted.count / 10], sorted[sorted.count * 95 / 100],
                     100 * Double(a.voicing.filter { $0 > 0.6 }.count) / Double(max(1, a.db.count)),
                     plan.speech ? "" : "(no clear speech: left alone)"))
        for c in plan.cuts { print(String(format: "   %7.2f - %7.2f  %4.2fs  %@", c.start, c.end, c.end - c.start, c.reason)) }
    }
}

/// Spectrogram of a stretch of a file with loudness and pitch drawn over it and cuts shaded
/// (grey = silence, red = um), for checking detections by eye.
func audioSheet(_ outPath: String, _ path: String, from t0: Double, to t1: Double) {
    let st = Settings.load()
    guard let audio = try? readMonoAudio(path, progress: { _ in }), let a = try? cachedAudio(path, progress: { _ in }) else { return }
    let plan = findDeadAir(a, st, ums: true)
    let pxPerSecond = 120.0, height = 260
    let width = Int((t1 - t0) * pxPerSecond)
    let ctx = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.setFillColor(NSColor.black.cgColor)
    ctx.fill(CGRect(x: 0, y: 0, width: width, height: height))
    // Spectrogram, 0-4 kHz, one column per pixel.
    let n = 512, log2n = vDSP_Length(9)
    let fft = vDSP.FFT(log2n: log2n, radix: .radix2, ofType: DSPSplitComplex.self)!
    let window = vDSP.window(ofType: Float.self, usingSequence: .hanningDenormalized, count: n, isHalfWindow: false)
    for x in 0..<width {
        let s = Int((t0 + Double(x) / pxPerSecond) * audioRate)
        guard s >= 0, s + n < audio.samples.count else { continue }
        var real = [Float](repeating: 0, count: n / 2), imag = [Float](repeating: 0, count: n / 2)
        let buffer = (0..<n).map { audio.samples[s + $0] * window[$0] }
        real.withUnsafeMutableBufferPointer { r in
            imag.withUnsafeMutableBufferPointer { im in
                var split = DSPSplitComplex(realp: r.baseAddress!, imagp: im.baseAddress!)
                buffer.withUnsafeBufferPointer { b in
                    b.baseAddress!.withMemoryRebound(to: DSPComplex.self, capacity: n / 2) { vDSP_ctoz($0, 2, &split, 1, vDSP_Length(n / 2)) }
                }
                fft.forward(input: split, output: &split)
            }
        }
        for y in 0..<200 {
            let k = Int(Double(y) / 200 * 128)   // bins up to 4 kHz
            let p = 10 * log10(real[k] * real[k] + imag[k] * imag[k] + 1e-9)
            let v = CGFloat(max(0, min(1, (p + 20) / 60)))
            ctx.setFillColor(CGColor(red: v, green: v * 0.8, blue: v * 0.3 + 0.1, alpha: 1))
            ctx.fill(CGRect(x: x, y: 50 + y, width: 1, height: 1))
        }
    }
    for c in plan.cuts where c.end > t0 && c.start < t1 {
        ctx.setFillColor(c.reason.contains("um") ? CGColor(red: 1, green: 0, blue: 0, alpha: 0.35) : CGColor(gray: 1, alpha: 0.25))
        ctx.fill(CGRect(x: (c.start - t0) * pxPerSecond, y: 0, width: (c.end - c.start) * pxPerSecond, height: Double(height)))
    }
    // Loudness (green, bottom strip) and pitch (cyan dots, 50-400 Hz mapped onto the spectrogram).
    for i in a.db.indices {
        let t = Double(i) * audioHop
        guard t >= t0, t < t1 else { continue }
        let x = (t - t0) * pxPerSecond
        ctx.setFillColor(NSColor.green.cgColor)
        ctx.fill(CGRect(x: x, y: 0, width: 1, height: Double(max(0, a.db[i] + 70)) * 0.7))
        if a.pitch[i] > 0 {
            ctx.setFillColor(NSColor.cyan.cgColor)
            ctx.fill(CGRect(x: x, y: 50 + Double(a.pitch[i]) / 4000 * 200, width: 1.5, height: 1.5))
        }
    }
    NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
    for s in stride(from: ceil(t0), to: t1, by: 1) {
        String(format: "%.0fs", s).draw(at: NSPoint(x: (s - t0) * pxPerSecond + 2, y: Double(height) - 14),
                                         withAttributes: [.font: NSFont.systemFont(ofSize: 10), .foregroundColor: NSColor.white])
    }
    let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: outPath) as CFURL, "public.png" as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, nil)
    CGImageDestinationFinalize(dest)
}

/// Prints the measurements frame by frame for a stretch of a file (for tuning).
func audioFrames(_ path: String, from t0: Double, to t1: Double) {
    guard let a = try? cachedAudio(path, progress: { _ in }) else { return }
    let sorted = a.db.sorted()
    let floor = sorted[sorted.count / 10], speech = sorted[sorted.count * 95 / 100]
    let voiced = a.flux.indices.filter { a.pitch[$0] > 0 && a.db[$0] > floor + max(6, 0.3 * (speech - floor)) }
    let fluxes = voiced.map { a.flux[$0] }.sorted(), cents = voiced.map { a.centroid[$0] }.sorted()
    print(String(format: "floor %.1f speech %.1f threshold %.1f  median voiced flux %.2f  centroid %.0f", floor, speech,
                 floor + max(6, 0.3 * (speech - floor)), fluxes.isEmpty ? 0 : fluxes[fluxes.count / 2], cents.isEmpty ? 0 : cents[cents.count / 2]))
    for i in a.db.indices where Double(i) * audioHop >= t0 && Double(i) * audioHop < t1 {
        print(String(format: "%6.2f  db %6.1f  f0 %5.0f  v %.2f  flux %5.2f  cent %5.0f", Double(i) * audioHop, a.db[i], a.pitch[i], a.voicing[i], a.flux[i], a.centroid[i]))
    }
}

// MARK: Command

/// Finds dead air (and optionally ums) in each file of a job for the Resolve script.
/// Job lines: id <tab> path. Result lines: id OK duration | id CUT start end reason |
/// id NOSPEECH | id NOAUDIO | id ERROR message.
func deadAirJob(jobPath: String, resultPath: String, ums: Bool, ui: Bool) {
    guard let job = try? String(contentsOfFile: jobPath, encoding: .utf8) else {
        FileHandle.standardError.write("can't read \(jobPath)\n".data(using: .utf8)!)
        exit(1)
    }
    let items = job.split(separator: "\n").compactMap { line -> (String, String)? in
        let p = line.split(separator: "\t", maxSplits: 1)
        return p.count == 2 ? (String(p[0]), String(p[1])) : nil
    }
    let settings = Settings.load()
    if ui { NSApplication.shared.setActivationPolicy(.accessory) }
    let window: ProgressWindow? = ui ? ProgressWindow() : nil
    window?.title.stringValue = ums ? "Listening for dead air and ums…" : "Listening for dead air…"
    window?.panel.title = "Cut Dead Air"
    let work = {
        var out = ""
        for (index, (id, path)) in items.enumerated() {
            if window?.cancelled == true { exit(2) }
            let name = (path as NSString).lastPathComponent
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
                guard let audio = try cachedAudio(path, progress: { part in
                    if window?.cancelled == true { exit(2) }
                    update(part)
                }) else {
                    out += "\(id)\tNOAUDIO\n"
                    continue
                }
                let plan = findDeadAir(audio, settings, ums: ums)
                guard plan.speech else {
                    out += "\(id)\tNOSPEECH\n"
                    continue
                }
                out += "\(id)\tOK\t\(audio.duration)\n"
                for c in plan.cuts { out += "\(id)\tCUT\t\(c.start)\t\(c.end)\t\(c.reason)\n" }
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
