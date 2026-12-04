// Vertical timelines for "Make Vertical Timeline": rewrites a timeline that Resolve exported as
// FCPXML into a vertical one, for Resolve to import. Each video clip is set to fill the frame and
// follows its subject with Position keyframes: Resolve turns those into the Inspector's own
// keyframes (Transform > Position), so the follow can be edited on the Edit page.
//
// Resolve writes a clip either as <asset-clip ref=...> or as <clip> holding a <video ref=...> (an
// edited reel came out that way). Checked in Resolve 21: an imported clip's
// <adjust-conform type="fill"/> becomes Scaling: Fill, and keyframes on <param name="position">
// become Position keyframes when their times are in the clip's own time (for an asset-clip, the
// asset's start plus seconds into the file). Position is a percentage of the frame height,
// measured before the clip is scaled to fill.

import Foundation

/// An exact time as FCPXML writes it: "390409/12s", "10s".
struct Rational {
    var n: Int64, d: Int64

    init(_ n: Int64, _ d: Int64) {
        func gcd(_ a: Int64, _ b: Int64) -> Int64 { b == 0 ? abs(a) : gcd(b, a % b) }
        let g = max(1, gcd(n, d))
        self.n = n / g * (d < 0 ? -1 : 1)
        self.d = abs(d) / g
    }

    init?(_ text: String?) {
        guard var t = text?.trimmingCharacters(in: .whitespaces), t.hasSuffix("s") else { return nil }
        t.removeLast()
        let p = t.split(separator: "/")
        guard let n = Int64(p[0]) else { return nil }
        let d = p.count > 1 ? Int64(p[1]) ?? 1 : 1
        self.init(n, d)
    }

    var seconds: Double { Double(n) / Double(d) }
    var text: String { d == 1 ? "\(n)s" : "\(n)/\(d)s" }
    static func + (a: Rational, b: Rational) -> Rational { Rational(a.n * b.d + b.n * a.d, a.d * b.d) }
    static func - (a: Rational, b: Rational) -> Rational { Rational(a.n * b.d - b.n * a.d, a.d * b.d) }
    static func * (a: Rational, k: Int64) -> Rational { Rational(a.n * k, a.d) }
}

/// Reads `inPath` (an FCPXML Resolve exported), writes `outPath` at `width`x`height` with every
/// horizontal video clip following its subject. Prints one line per clip for the script's log:
/// "CLIP <tab> name <tab> keyframes" or "SKIP <tab> name <tab> why".
func verticalXML(_ inPath: String, _ outPath: String, width: Int, height: Int) {
    guard let doc = try? XMLDocument(contentsOf: URL(fileURLWithPath: inPath), options: [.nodePreserveAll]),
          let root = doc.rootElement() else {
        FileHandle.standardError.write("can't read \(inPath)\n".data(using: .utf8)!)
        exit(1)
    }
    func elements(_ xpath: String, _ node: XMLNode = root) -> [XMLElement] {
        ((try? node.nodes(forXPath: xpath)) ?? []).compactMap { $0 as? XMLElement }
    }
    func attr(_ e: XMLElement, _ name: String) -> String? { e.attribute(forName: name)?.stringValue }
    func set(_ e: XMLElement, _ name: String, _ value: String) {
        if let a = e.attribute(forName: name) { a.stringValue = value } else {
            e.addAttribute(XMLNode.attribute(withName: name, stringValue: value) as! XMLNode)
        }
    }

    struct Format { var width: Double, height: Double, frame: Rational }
    struct Asset { var path: String?, start: Rational, format: String?, video: Bool, duration: Rational }
    var formats: [String: Format] = [:]
    for f in elements("/fcpxml/resources/format") {
        guard let id = attr(f, "id") else { continue }
        formats[id] = Format(width: Double(attr(f, "width") ?? "") ?? 0, height: Double(attr(f, "height") ?? "") ?? 0,
                             frame: Rational(attr(f, "frameDuration")) ?? Rational(1, 24))
    }
    var assets: [String: Asset] = [:]
    for a in elements("/fcpxml/resources/asset") {
        guard let id = attr(a, "id") else { continue }
        let src = elements("media-rep", a).first.flatMap { attr($0, "src") } ?? attr(a, "src")
        assets[id] = Asset(path: src.flatMap { URL(string: $0)?.path }, start: Rational(attr(a, "start")) ?? Rational(0, 1),
                           format: attr(a, "format"), video: attr(a, "hasVideo") == "1",
                           duration: Rational(attr(a, "duration")) ?? Rational(0, 1))
    }
    guard let sequence = elements("//sequence").first, let resources = elements("/fcpxml/resources").first,
          let base = formats[attr(sequence, "format") ?? ""] else {
        FileHandle.standardError.write("no sequence in \(inPath)\n".data(using: .utf8)!)
        exit(1)
    }

    // The vertical frame, as its own format.
    let format = XMLElement(name: "format")
    for (k, v) in [("id", "rVertical"), ("name", "FFVideoFormatRateUndefined"), ("width", "\(width)"),
                   ("height", "\(height)"), ("frameDuration", base.frame.text)] { set(format, k, v) }
    resources.insertChild(format, at: 0)
    set(sequence, "format", "rVertical")

    let aspect = Double(width) / Double(height)
    var out = ""
    // Each clip with the asset it shows, and how its own time maps to seconds into the file:
    // seconds = time + shift. An asset-clip's time is the source time; a <clip>'s is its own, mapped
    // to the source by its <video> (source = video start + time - video offset).
    var targets: [(XMLElement, XMLElement)] = []   // (clip to change, element naming the asset)
    for clip in elements(".//asset-clip", sequence) { targets.append((clip, clip)) }
    for clip in elements(".//clip", sequence) {
        if let video = elements("video", clip).first { targets.append((clip, video)) }
    }
    for (clip, ref) in targets {
        let name = attr(clip, "name") ?? "clip"
        guard let asset = assets[attr(ref, "ref") ?? ""], asset.video else { continue }
        let shift = ref === clip ? Rational(0, 1) - asset.start
            : (Rational(attr(ref, "start")) ?? asset.start) - (Rational(attr(ref, "offset")) ?? Rational(0, 1)) - asset.start
        guard let path = asset.path, FileManager.default.fileExists(atPath: path) else { out += "SKIP\t\(name)\tfile not found\n"; continue }
        let source = formats[asset.format ?? attr(clip, "format") ?? ""] ?? base
        if asset.duration.n == 0 { out += "SKIP\t\(name)\tphoto\n"; continue }
        if source.width <= source.height * aspect + 1 { out += "SKIP\t\(name)\talready vertical\n"; continue }
        guard let track = try? cachedTrack(path, aspect: aspect, progress: { _ in }) else {
            out += "SKIP\t\(name)\tcouldn't track\n"
            continue
        }
        // The part of the file this clip uses, in seconds into the file.
        let clipStart = Rational(attr(clip, "start")) ?? (Rational(0, 1) - shift)
        let duration = Rational(attr(clip, "duration")) ?? Rational(0, 1)
        let from = (clipStart + shift).seconds, to = from + duration.seconds
        // The path's keyframes inside the clip, plus the nearest one either side so the ends ease.
        let keys = cameraPath(track, aspect: aspect)
        var chosen = keys.filter { $0.0 >= from && $0.0 <= to }
        if let before = keys.last(where: { $0.0 < from }) { chosen.insert(before, at: 0) }
        if let after = keys.first(where: { $0.0 > to }) { chosen.append(after) }
        if chosen.isEmpty, let nearest = keys.min(by: { abs($0.0 - from) < abs($1.0 - from) }) { chosen = [nearest] }

        // Fill the frame, and slide so the subject (x, across the source width) is in the middle.
        // Position counts before the fill scaling, where the source is as wide as the frame.
        for old in elements("adjust-conform", clip) { old.detach() }
        let conform = XMLElement(name: "adjust-conform")
        set(conform, "type", "fill")
        let transform = elements("adjust-transform", clip).first ?? XMLElement(name: "adjust-transform")
        if transform.parent == nil {
            for (k, v) in [("scale", "1 1"), ("anchor", "0 0")] { set(transform, k, v) }
        }
        let y = (attr(transform, "position") ?? "0 0").split(separator: " ").dropFirst().first.map(String.init) ?? "0"
        // A clip someone zoomed in on keeps its zoom, and the slide grows with it.
        let zoom = Double((attr(transform, "scale") ?? "1 1").split(separator: " ").first ?? "1") ?? 1
        transform.removeAttribute(forName: "position")
        for old in elements("param[@name='position']", transform) { old.detach() }
        let param = XMLElement(name: "param")
        set(param, "name", "position")
        let animation = XMLElement(name: "keyframeAnimation")
        for (t, x) in chosen {
            let frames = Int64((t / source.frame.seconds).rounded())
            let keyframe = XMLElement(name: "keyframe")
            set(keyframe, "time", (source.frame * frames - shift).text)
            set(keyframe, "value", String(format: "%.4f %@", (0.5 - x) * zoom * Double(width) / Double(height) * 100, y))
            animation.addChild(keyframe)
        }
        param.addChild(animation)
        transform.addChild(param)
        // Clip adjustments go first, in this order: anything before them stays where it is.
        let early: Set<String> = ["note", "conform-rate", "timeMap", "adjust-crop", "adjust-corners"]
        transform.detach()
        let children = clip.children ?? []
        let at = children.firstIndex { !early.contains($0.name ?? "") } ?? children.count
        clip.insertChild(transform, at: at)
        clip.insertChild(conform, at: at)
        out += "CLIP\t\(name)\t\(chosen.count)\n"
    }
    do {
        try doc.xmlData(options: [.nodePrettyPrint]).write(to: URL(fileURLWithPath: outPath))
    } catch {
        FileHandle.standardError.write("can't write \(outPath)\n".data(using: .utf8)!)
        exit(1)
    }
    print(out, terminator: "")
}
